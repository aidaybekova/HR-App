"""
Management command: notify_late

For each active employee who hasn't clocked in by the cutoff time
(default: 10:30 AM today), notify their direct manager (or HR Admins
if no manager). Idempotent — uses a per-day flag on the AttendanceRecord's
notes field to avoid double-sending.

Usage:
    python manage.py notify_late
    python manage.py notify_late --cutoff 11:00
    python manage.py notify_late --dry-run
"""

from datetime import datetime, time as dt_time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.urls import reverse
from django.utils import timezone

from employees.models import Employee
from leave.models import LeaveRequest
from attendance.models import AttendanceRecord
from notifications.models import Notification
from notifications.utils import create_notification

User = get_user_model()


# Marker we'll write into the record's notes field to prevent
# sending the same notification twice in one day.
NOTIFIED_MARKER = '[notified-late]'


class Command(BaseCommand):
    help = 'Notify managers about employees who have not clocked in yet today.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--cutoff',
            type=str,
            default='10:30',
            help='Cutoff time in HH:MM format (default: 10:30).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would happen without sending notifications.',
        )

    def handle(self, *args, **options):
        # Parse cutoff
        try:
            h, m = options['cutoff'].split(':')
            cutoff = dt_time(int(h), int(m))
        except (ValueError, AttributeError):
            self.stderr.write(self.style.ERROR('Invalid --cutoff format. Use HH:MM.'))
            return

        today = timezone.localdate()
        now = timezone.localtime()
        dry = options['dry_run']

        # Only run if it's past the cutoff
        cutoff_today = timezone.make_aware(
            datetime.combine(today, cutoff),
            timezone.get_current_timezone(),
        )
        if now < cutoff_today:
            self.stdout.write(self.style.WARNING(
                f'Current time {now.strftime("%H:%M")} is before cutoff '
                f'{cutoff.strftime("%H:%M")} — nothing to do yet.'
            ))
            return

        self.stdout.write(self.style.MIGRATE_HEADING(
            f'Checking late arrivals as of {now.strftime("%H:%M")} '
            f'(cutoff: {cutoff.strftime("%H:%M")}){" (DRY RUN)" if dry else ""}'
        ))

        # Active employees
        active_employees = Employee.objects.select_related(
            'user', 'manager__user'
        ).filter(status=Employee.Status.ACTIVE)

        # On approved leave today
        on_leave_ids = set(
            LeaveRequest.objects.filter(
                status=LeaveRequest.Status.APPROVED,
                start_date__lte=today,
                end_date__gte=today,
            ).values_list('employee_id', flat=True)
        )

        # Today's records keyed by employee_id
        records_today = {
            r.employee_id: r for r in AttendanceRecord.objects.filter(work_date=today)
        }

        # HR Admins (fallback recipients)
        hr_admins = list(User.objects.filter(role='HR_ADMIN', is_active=True))

        notified_count = 0
        skipped_already_in = 0
        skipped_on_leave = 0
        skipped_already_notified = 0

        for emp in active_employees:
            # Skip if on leave
            if emp.id in on_leave_ids:
                skipped_on_leave += 1
                continue

            # Skip if already clocked in
            record = records_today.get(emp.id)
            if record and record.clock_in:
                skipped_already_in += 1
                continue

            # Skip if already notified today
            if record and NOTIFIED_MARKER in (record.notes or ''):
                skipped_already_notified += 1
                continue

            # Pick recipients
            recipients = []
            if emp.manager and emp.manager.user:
                recipients.append(emp.manager.user)
            else:
                recipients.extend(hr_admins)

            if not recipients:
                continue

            # Send notifications
            detail_url = reverse('attendance:team')
            title = f'{emp.user.full_name} has not clocked in yet'
            message = (
                f'{emp.user.full_name} ({emp.employee_id}) is not present yet '
                f'as of {now.strftime("%H:%M")}.'
            )

            if not dry:
                for recipient in recipients:
                    create_notification(
                        recipient=recipient,
                        title=title,
                        message=message,
                        kind=Notification.Kind.WARNING,
                        link=detail_url,
                    )
                # Mark this record so we don't re-notify
                if record:
                    record.notes = ((record.notes or '') + ' ' + NOTIFIED_MARKER).strip()
                    record.save(update_fields=['notes', 'updated_at'])
                else:
                    AttendanceRecord.objects.create(
                        employee=emp,
                        work_date=today,
                        status=AttendanceRecord.Status.ABSENT,
                        notes=NOTIFIED_MARKER,
                    )

            self.stdout.write(
                f'  → Notified {len(recipients)} recipient(s) about {emp.user.full_name}'
            )
            notified_count += 1

        # Summary
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS(f'  ⚠ Notifications sent:       {notified_count}'))
        self.stdout.write(self.style.HTTP_INFO(f'  ✓ Already clocked in:       {skipped_already_in}'))
        self.stdout.write(self.style.HTTP_INFO(f'  ⊘ On approved leave:         {skipped_on_leave}'))
        self.stdout.write(self.style.HTTP_INFO(f'  – Already notified today:   {skipped_already_notified}'))
        self.stdout.write('')
        if dry:
            self.stdout.write(self.style.NOTICE('Dry run — no notifications sent.'))
        else:
            self.stdout.write(self.style.SUCCESS('Done.'))