"""
Attendance models.

WorkSchedule — defines the standard work day (org-wide for now).
AttendanceRecord — one row per employee per day, tracks clock-in/out.
"""

from datetime import time, datetime, timedelta
from decimal import Decimal

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from employees.models import Employee


class WorkSchedule(models.Model):
    """
    The standard work day. One active row at a time (singleton pattern).

    Used to:
    - Decide if a clock-in counts as 'late' (clock_in > start_time + grace)
    - Compute expected hours per day
    - Drive 'on time' percentages in reports
    """

    name = models.CharField(
        max_length=100,
        default='Default Schedule',
        verbose_name=_('Name'),
    )
    start_time = models.TimeField(
        default=time(9, 0),
        verbose_name=_('Start time'),
        help_text=_('When the work day officially starts.'),
    )
    end_time = models.TimeField(
        default=time(18, 0),
        verbose_name=_('End time'),
        help_text=_('When the work day officially ends.'),
    )
    lunch_minutes = models.PositiveIntegerField(
        default=60,
        verbose_name=_('Lunch break (minutes)'),
    )
    late_grace_minutes = models.PositiveIntegerField(
        default=10,
        verbose_name=_('Late grace period (minutes)'),
        help_text=_('Clock-in within this many minutes after start is still on time.'),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_('Active'),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Work Schedule')
        verbose_name_plural = _('Work Schedules')

    def __str__(self):
        return f'{self.name} ({self.start_time}–{self.end_time})'

    @property
    def expected_hours(self):
        """Daily expected work hours, excluding lunch."""
        today = timezone.localdate()
        start_dt = datetime.combine(today, self.start_time)
        end_dt = datetime.combine(today, self.end_time)
        total_min = (end_dt - start_dt).total_seconds() / 60
        return round((total_min - self.lunch_minutes) / 60, 2)

    @classmethod
    def get_active(cls):
        """Return the currently active schedule, or create one with defaults."""
        schedule = cls.objects.filter(is_active=True).first()
        if not schedule:
            schedule = cls.objects.create()
        return schedule


class AttendanceRecord(models.Model):
    """
    One attendance record per employee per day.
    """

    class Status(models.TextChoices):
        PRESENT  = 'PRESENT',  _('Present')
        LATE     = 'LATE',     _('Late')
        ABSENT   = 'ABSENT',   _('Absent')
        HALF_DAY = 'HALF_DAY', _('Half day')
        ON_LEAVE = 'ON_LEAVE', _('On leave')

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='attendance_records',
        verbose_name=_('Employee'),
    )
    work_date = models.DateField(
        verbose_name=_('Work date'),
        help_text=_('The calendar day this record is for.'),
    )
    clock_in = models.DateTimeField(
        null=True, blank=True,
        verbose_name=_('Clock in'),
    )
    clock_out = models.DateTimeField(
        null=True, blank=True,
        verbose_name=_('Clock out'),
    )
    hours_worked = models.DecimalField(
        max_digits=5, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Hours worked'),
    )
    late_minutes = models.PositiveIntegerField(
        default=0,
        verbose_name=_('Minutes late'),
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.ABSENT,
        verbose_name=_('Status'),
    )
    notes = models.TextField(
        blank=True,
        verbose_name=_('Notes'),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-work_date', '-clock_in']
        constraints = [
            models.UniqueConstraint(
                fields=['employee', 'work_date'],
                name='unique_employee_per_day',
            )
        ]
        indexes = [
            models.Index(fields=['employee', '-work_date']),
            models.Index(fields=['work_date', 'status']),
        ]
        verbose_name = _('Attendance record')
        verbose_name_plural = _('Attendance records')

    def __str__(self):
        return f'{self.employee.employee_id} · {self.work_date} · {self.get_status_display()}'

    @property
    def is_clocked_in(self):
        """Currently working (clocked in but not out)."""
        return self.clock_in is not None and self.clock_out is None

    @property
    def duration_so_far(self):
        """
        For someone currently clocked in (no clock_out yet), returns a
        timedelta of how long they've been working. Returns None otherwise.
        """
        if self.clock_in and not self.clock_out:
            return timezone.now() - self.clock_in
        return None

    def compute_hours_and_status(self, schedule=None):
        """
        Given the current clock_in / clock_out, fill in:
        - hours_worked  (rounded to 0.01)
        - late_minutes  (vs the active WorkSchedule + grace)
        - status        (PRESENT / LATE / HALF_DAY)

        Does NOT save; the caller saves.
        """
        if schedule is None:
            schedule = WorkSchedule.get_active()

        # Hours
        if self.clock_in and self.clock_out:
            seconds = (self.clock_out - self.clock_in).total_seconds()
            # Subtract lunch break if worked >= 6 hours
            if seconds >= 6 * 3600:
                seconds -= schedule.lunch_minutes * 60
            self.hours_worked = Decimal(round(max(seconds, 0) / 3600, 2))
        else:
            self.hours_worked = Decimal('0')

        # Late detection
        if self.clock_in:
            scheduled_start = timezone.make_aware(
                datetime.combine(self.work_date, schedule.start_time),
                timezone.get_current_timezone(),
            )
            grace_end = scheduled_start + timedelta(minutes=schedule.late_grace_minutes)
            if self.clock_in > grace_end:
                self.late_minutes = int((self.clock_in - scheduled_start).total_seconds() / 60)
            else:
                self.late_minutes = 0

        # Status
        if self.hours_worked == 0 and self.clock_in is None:
            self.status = self.Status.ABSENT
        elif self.clock_in and not self.clock_out:
            # Still clocked in — provisional status
            self.status = self.Status.LATE if self.late_minutes > 0 else self.Status.PRESENT
        elif self.hours_worked < schedule.expected_hours / 2:
            self.status = self.Status.HALF_DAY
        elif self.late_minutes > 0:
            self.status = self.Status.LATE
        else:
            self.status = self.Status.PRESENT