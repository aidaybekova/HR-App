"""
Tests for leave approval balance handling.

Covers the fix where approving a request larger than the remaining
balance would push used_days negative.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from employees.models import Department, Position, Employee
from leave.models import LeaveType, LeaveBalance, LeaveRequest

User = get_user_model()


class ApproveBalanceGuardTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name='Engineering', code='ENG')
        self.pos = Position.objects.create(title='Dev', department=self.dept, base_salary=0)
        self.hr = User.objects.create_user(
            email='hr@example.com', password='pw-test-12345', role='HR_ADMIN',
        )
        self.emp_user = User.objects.create_user(
            email='emp@example.com', password='pw-test-12345', role='EMPLOYEE',
        )
        self.employee = Employee.objects.create(
            user=self.emp_user, employee_id='EMP0001', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        self.ltype = LeaveType.objects.create(
            name='Annual', code='ANNUAL', default_days_per_year=20,
        )
        start = date(2026, 6, 1)
        # Only 1 day remaining, but the request spans a full work week (5 days)
        self.balance = LeaveBalance.objects.create(
            employee=self.employee, leave_type=self.ltype, year=start.year,
            total_days=Decimal('20.0'), used_days=Decimal('19.0'),
        )
        self.req = LeaveRequest.objects.create(
            employee=self.employee, leave_type=self.ltype,
            start_date=start, end_date=start + timedelta(days=4),
            reason='Holiday', status=LeaveRequest.Status.PENDING,
        )

    def test_over_balance_approval_is_blocked(self):
        self.assertEqual(self.req.total_days, Decimal('5.0'))
        self.client.force_login(self.hr)
        self.client.post(reverse('leave:approve', kwargs={'pk': self.req.pk}))

        self.req.refresh_from_db()
        self.balance.refresh_from_db()
        # Still pending; balance untouched (no negative remaining)
        self.assertEqual(self.req.status, LeaveRequest.Status.PENDING)
        self.assertEqual(self.balance.used_days, Decimal('19.0'))
