"""
Seed default leave types and create LeaveBalance rows for all employees
for the current year.

Usage:
    python manage.py seed_leave_types
    python manage.py seed_leave_types --clear     # wipe existing types first
    python manage.py seed_leave_types --year 2027 # for a specific year
"""

from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from employees.models import Employee
from leave.models import LeaveType, LeaveBalance


# Default leave types tuned to Uzbekistan labor law.
# Annual = 21 days/year is the statutory minimum.
DEFAULT_LEAVE_TYPES = [
    {
        'name': 'Annual Leave',
        'code': 'ANNUAL',
        'description': 'Paid yearly vacation leave. Statutory 21 days per year.',
        'default_days_per_year': 21,
        'is_paid': True,
        'requires_approval': True,
        'color': '#10B981',  # green
    },
    {
        'name': 'Sick Leave',
        'code': 'SICK',
        'description': 'Paid leave for illness or medical appointments.',
        'default_days_per_year': 10,
        'is_paid': True,
        'requires_approval': True,
        'color': '#3B82F6',  # blue
    },
    {
        'name': 'Unpaid Leave',
        'code': 'UNPAID',
        'description': 'Unpaid leave for personal reasons.',
        'default_days_per_year': 0,  # no cap
        'is_paid': False,
        'requires_approval': True,
        'color': '#94A3B8',  # gray
    },
    {
        'name': 'Maternity Leave',
        'code': 'MATERNITY',
        'description': 'Maternity / parental leave. Statutory 126 days minimum.',
        'default_days_per_year': 126,
        'is_paid': True,
        'requires_approval': True,
        'color': '#EC4899',  # pink
    },
]


class Command(BaseCommand):
    help = 'Seed default leave types and create balance rows for the current year.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Delete all existing leave types and balances first.',
        )
        parser.add_argument(
            '--year',
            type=int,
            default=date.today().year,
            help='Year to create LeaveBalance rows for (default: current year).',
        )

    @transaction.atomic
    def handle(self, *args, **opts):
        clear = opts['clear']
        year = opts['year']

        # ---- Optional wipe -------------------------------------------------
        if clear:
            self.stdout.write(self.style.WARNING(
                'Clearing existing LeaveBalance and LeaveType records...'
            ))
            LeaveBalance.objects.all().delete()
            LeaveType.objects.all().delete()

        # ---- Create / get-or-create leave types ----------------------------
        self.stdout.write('Creating leave types...')
        types_by_code = {}
        for cfg in DEFAULT_LEAVE_TYPES:
            obj, created = LeaveType.objects.get_or_create(
                code=cfg['code'],
                defaults=cfg,
            )
            types_by_code[cfg['code']] = obj
            tag = '+' if created else '='
            self.stdout.write(f'  {tag} {obj.name} ({obj.code})')

        # ---- Create LeaveBalance rows for all employees --------------------
        self.stdout.write(f'\nCreating LeaveBalance rows for {year}...')
        employees = Employee.objects.select_related('user').all()
        created_count = 0
        skipped_count = 0

        for emp in employees:
            for leave_type in types_by_code.values():
                _, created = LeaveBalance.objects.get_or_create(
                    employee=emp,
                    leave_type=leave_type,
                    year=year,
                    defaults={
                        'total_days': leave_type.default_days_per_year,
                        'used_days': 0,
                    },
                )
                if created:
                    created_count += 1
                else:
                    skipped_count += 1

        # ---- Done ---------------------------------------------------------
        self.stdout.write(self.style.SUCCESS(
            f'\nDone. {len(types_by_code)} leave types ready, '
            f'{created_count} balance rows created, '
            f'{skipped_count} already existed.'
        ))