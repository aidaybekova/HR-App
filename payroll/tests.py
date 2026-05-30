"""
Regression tests for payroll processing.

Covers the bug where process_period queried AttendanceRecord with a
non-existent `date` field instead of `work_date`, which crashed payroll
for any hourly employee.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from employees.models import Department, Position, Employee
from attendance.models import AttendanceRecord
from payroll.models import SalaryProfile, PayrollPeriod, Payslip

User = get_user_model()


class ProcessPeriodHourlyTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name='Engineering', code='ENG')
        self.pos = Position.objects.create(
            title='Developer', department=self.dept, base_salary=Decimal('1000000'),
        )
        self.hr = User.objects.create_user(
            email='hr@example.com', password='pw-test-12345', role='HR_ADMIN',
            is_staff=True,
        )
        self.emp_user = User.objects.create_user(
            email='worker@example.com', password='pw-test-12345', role='EMPLOYEE',
        )
        self.employee = Employee.objects.create(
            user=self.emp_user, employee_id='EMP0001', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        SalaryProfile.objects.create(
            employee=self.employee, pay_type=SalaryProfile.PayType.HOURLY,
            hourly_rate=Decimal('50000'),
        )
        # Two attendance days inside May 2026: 8 + 7 = 15 hours
        for d, hours in [(date(2026, 5, 4), '8.00'), (date(2026, 5, 5), '7.00')]:
            AttendanceRecord.objects.create(
                employee=self.employee, work_date=d,
                hours_worked=Decimal(hours),
                status=AttendanceRecord.Status.PRESENT,
            )
        self.period = PayrollPeriod.objects.create(
            name='May 2026', month=date(2026, 5, 1),
            status=PayrollPeriod.Status.DRAFT,
        )

    def test_process_period_hourly_does_not_crash_and_computes_pay(self):
        self.client.force_login(self.hr)
        url = reverse('payroll:process_period', kwargs={'pk': self.period.pk})
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 302)  # redirect, not a 500

        slip = Payslip.objects.get(period=self.period, employee=self.employee)
        # 15 hrs * 50,000 = 750,000 gross
        self.assertEqual(slip.hours_worked, Decimal('15.00'))
        self.assertEqual(slip.gross_pay, Decimal('750000.00'))
        # 12% tax -> 90,000 ; net 660,000
        self.assertEqual(slip.total_deductions, Decimal('90000.00'))
        self.assertEqual(slip.net_pay, Decimal('660000.00'))

        self.period.refresh_from_db()
        self.assertEqual(self.period.status, PayrollPeriod.Status.PROCESSED)
