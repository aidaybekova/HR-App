"""
Management command: mark_absences

For each active employee, ensure an AttendanceRecord exists for the
given date. If the employee did not clock in AND is not on approved
leave for that day, mark them ABSENT.

Usage:
    python manage.py mark_absences              # mark today
    python manage.py mark_absences --date 2026-05-28
    python manage.py mark_absences --dry-run    # show what would happen
"""

from datetime import datetime, date as dt_date

from django.core.management.base import BaseCommand
from django.utils import timezone

from employees.models import Employee
from leave.models import LeaveRequest
from attendance.models import AttendanceRecord


class Command(BaseCommand):
    help = 'Mark absent employees for a given date.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--date',
            type=str,
            help='Target date in YYYY-MM-DD format (defaults to today).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would happen without changing anything.',
        )

    def handle(self, *args, **options):
        # Resolve target date
        if options['date']:
            try:
                target = datetime.strptime(options['date'], '%Y-%m-%d').date()
            except ValueError:
                self.stderr.write(self.style.ERROR('Invalid --date format. Use YYYY-MM-DD.'))
                return
        else:
            target = timezone.localdate()

        dry = options['dry_run']
        self.stdout.write(self.style.MIGRATE_HEADING(
            f'Processing absences for {target}{" (DRY RUN)" if dry else ""}'
        ))

        # Active employees only
        active_employees = Employee.objects.filter(status=Employee.Status.ACTIVE)

        # Employees on approved leave covering target
        on_leave_ids = set(
            LeaveRequest.objects.filter(
                status=LeaveRequest.Status.APPROVED,
                start_date__lte=target,
                end_date__gte=target,
            ).values_list('employee_id', flat=True)
        )

        # Existing records for target
        existing_records = {
            r.employee_id: r for r in AttendanceRecord.objects.filter(work_date=target)
        }

        absent_count = 0
        on_leave_count = 0
        already_clocked_count = 0
        skipped_count = 0

        for emp in active_employees:
            existing = existing_records.get(emp.id)

            if existing and existing.clock_in:
                # Already clocked in — nothing to do
                already_clocked_count += 1
                continue

            if emp.id in on_leave_ids:
                # On approved leave
                if existing:
                    if existing.status != AttendanceRecord.Status.ON_LEAVE:
                        if not dry:
                            existing.status = AttendanceRecord.Status.ON_LEAVE
                            existing.save(update_fields=['status', 'updated_at'])
                else:
                    if not dry:
                        AttendanceRecord.objects.create(
                            employee=emp,
                            work_date=target,
                            status=AttendanceRecord.Status.ON_LEAVE,
                        )
                on_leave_count += 1
                continue

            # Genuine absence (no clock-in, not on leave)
            if existing:
                if existing.status != AttendanceRecord.Status.ABSENT:
                    if not dry:
                        existing.status = AttendanceRecord.Status.ABSENT
                        existing.save(update_fields=['status', 'updated_at'])
            else:
                if not dry:
                    AttendanceRecord.objects.create(
                        employee=emp,
                        work_date=target,
                        status=AttendanceRecord.Status.ABSENT,
                    )
            absent_count += 1

        # Summary
        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS(f'  ✓ Already clocked in:  {already_clocked_count}'))
        self.stdout.write(self.style.WARNING(f'  ⊘ On approved leave:    {on_leave_count}'))
        self.stdout.write(self.style.ERROR(  f'  ✗ Marked absent:        {absent_count}'))
        self.stdout.write(self.style.HTTP_INFO(f'  – Skipped (inactive):  {skipped_count}'))
        self.stdout.write('')
        if dry:
            self.stdout.write(self.style.NOTICE('Dry run — no changes saved.'))
        else:
            self.stdout.write(self.style.SUCCESS(f'Done. Processed {active_employees.count()} active employees.'))