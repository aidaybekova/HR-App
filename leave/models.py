"""
Leave management models.

Three concepts:
- LeaveType: categories of leave (Annual, Sick, Unpaid, ...).
- LeaveBalance: how many days an employee has left this year, per type.
- LeaveRequest: an actual leave request and its approval state.
"""

from datetime import date, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from employees.models import Employee


# ===========================================================================
# LeaveType
# ===========================================================================

class LeaveType(models.Model):
    """
    A category of leave — e.g. Annual, Sick, Unpaid, Maternity.

    `default_days_per_year` is used to auto-create LeaveBalance rows when
    an employee is hired or a new year starts. Use 0 for unlimited / unpaid.
    """

    # The seeded leave types are a fixed lookup keyed by `code`. The stored
    # `name` is canonical English; map each known code to a translatable label
    # so the UI can show it in the active language (custom codes fall back to
    # the stored name). These literals are what makemessages extracts.
    CODE_LABELS = {
        'ANNUAL':    _('Annual Leave'),
        'SICK':      _('Sick Leave'),
        'UNPAID':    _('Unpaid Leave'),
        'MATERNITY': _('Maternity Leave'),
    }

    name = models.CharField(
        _('name'),
        max_length=50,
        unique=True,
    )
    code = models.CharField(
        _('code'),
        max_length=20,
        unique=True,
        help_text=_('Short code like ANNUAL, SICK, UNPAID.'),
    )
    description = models.TextField(_('description'), blank=True)

    default_days_per_year = models.PositiveIntegerField(
        _('default days per year'),
        default=0,
        help_text=_('0 means no fixed allowance (unlimited / unpaid).'),
    )
    is_paid = models.BooleanField(_('is paid'), default=True)
    requires_approval = models.BooleanField(_('requires approval'), default=True)

    # Visual cue for the UI — a hex color for badges
    color = models.CharField(
        _('color'),
        max_length=7,
        default='#4F46E5',
        help_text=_('Hex color, e.g. #4F46E5'),
    )

    is_active = models.BooleanField(_('is active'), default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _('Leave type')
        verbose_name_plural = _('Leave types')
        ordering = ['name']

    def __str__(self):
        return self.name

    @property
    def display_name(self):
        """Locale-aware label for templates. Falls back to the stored English
        name for any custom code not in CODE_LABELS."""
        return self.CODE_LABELS.get(self.code, self.name)


# ===========================================================================
# LeaveBalance
# ===========================================================================

class LeaveBalance(models.Model):
    """
    Per-employee, per-year, per-leave-type day allowance.

    `total_days` = the allowance for the year.
    `used_days`  = sum of approved leave already taken.
    `remaining`  = computed property.
    """

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='leave_balances',
        verbose_name=_('employee'),
    )
    leave_type = models.ForeignKey(
        LeaveType,
        on_delete=models.CASCADE,
        related_name='balances',
        verbose_name=_('leave type'),
    )
    year = models.PositiveIntegerField(_('year'))

    total_days = models.DecimalField(
        _('total days'),
        max_digits=5,
        decimal_places=1,
        default=0,
    )
    used_days = models.DecimalField(
        _('used days'),
        max_digits=5,
        decimal_places=1,
        default=0,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Leave balance')
        verbose_name_plural = _('Leave balances')
        unique_together = [['employee', 'leave_type', 'year']]
        ordering = ['-year', 'leave_type__name']

    def __str__(self):
        return f'{self.employee.user.full_name} — {self.leave_type.name} {self.year}'

    @property
    def remaining_days(self):
        return self.total_days - self.used_days

    @property
    def usage_percent(self):
        if self.total_days <= 0:
            return 0
        return int((self.used_days / self.total_days) * 100)


# ===========================================================================
# LeaveRequest
# ===========================================================================

class LeaveRequest(models.Model):
    """One leave request, with an approval workflow."""

    class Status(models.TextChoices):
        PENDING   = 'PENDING',   _('Pending')
        APPROVED  = 'APPROVED',  _('Approved')
        REJECTED  = 'REJECTED',  _('Rejected')
        CANCELLED = 'CANCELLED', _('Cancelled')

    # ---- Who & what -------------------------------------------------------
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='leave_requests',
        verbose_name=_('employee'),
    )
    leave_type = models.ForeignKey(
        LeaveType,
        on_delete=models.PROTECT,
        related_name='requests',
        verbose_name=_('leave type'),
    )

    start_date = models.DateField(_('start date'))
    end_date = models.DateField(_('end date'))
    total_days = models.DecimalField(
        _('total days'),
        max_digits=5,
        decimal_places=1,
        default=0,
        help_text=_('Auto-calculated from start and end date.'),
    )

    reason = models.TextField(
        _('reason'),
        help_text=_('Why are you requesting this leave?'),
    )

    # ---- Approval workflow ------------------------------------------------
    status = models.CharField(
        _('status'),
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_leave_requests',
        verbose_name=_('approver'),
        help_text=_('The user who made the decision (Manager or HR).'),
    )
    decision_comment = models.TextField(
        _('decision comment'),
        blank=True,
        help_text=_('Optional message from the approver.'),
    )
    decided_at = models.DateTimeField(_('decided at'), null=True, blank=True)

    # ---- Timestamps -------------------------------------------------------
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Leave request')
        verbose_name_plural = _('Leave requests')
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.employee.user.full_name} — {self.leave_type.name} ({self.status})'

    # ---- Computed -------------------------------------------------------------

    def calculate_days(self):
        """
        Count weekdays between start_date and end_date (inclusive).
        Saturdays and Sundays are not counted. We don't yet model
        public holidays — that can be a later upgrade.
        """
        if not self.start_date or not self.end_date:
            return 0
        if self.end_date < self.start_date:
            return 0

        days = 0
        current = self.start_date
        while current <= self.end_date:
            if current.weekday() < 5:  # 0=Mon ... 4=Fri
                days += 1
            current += timedelta(days=1)
        return days

    # ---- Validation -------------------------------------------------------

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({
                'end_date': _('End date cannot be earlier than start date.'),
            })

    def save(self, *args, **kwargs):
        # Auto-calculate total_days before saving
        self.total_days = self.calculate_days()
        super().save(*args, **kwargs)

    # ---- Workflow helpers -------------------------------------------------

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def is_approved(self):
        return self.status == self.Status.APPROVED

    @property
    def is_rejected(self):
        return self.status == self.Status.REJECTED

    @property
    def is_cancelled(self):
        return self.status == self.Status.CANCELLED

    def can_be_approved_by(self, user):
        """
        A request can be approved by:
        - The employee's direct manager (Employee.manager.user)
        - Any HR Admin
        It can NOT be approved by the requester themselves.
        """
        if not user.is_authenticated:
            return False
        if user.id == self.employee.user_id:
            return False  # can't approve your own request
        if not self.is_pending:
            return False
        if user.is_hr_admin:
            return True
        # Manager check: does the requester's manager.user equal `user`?
        emp_manager = self.employee.manager
        if emp_manager and emp_manager.user_id == user.id:
            return True
        return False

    def can_be_cancelled_by(self, user):
        """Requester can cancel their own pending request."""
        if not user.is_authenticated:
            return False
        if not self.is_pending:
            return False
        return user.id == self.employee.user_id