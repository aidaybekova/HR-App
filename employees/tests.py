"""
Tests for employee directory access control.

Covers the fix where any MANAGER could see every employee's sensitive
PII; a manager may now only see sensitive data for their own direct
reports (HR and the employee themselves still can).
"""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from employees.models import Department, Position, Employee

User = get_user_model()


class EmployeeDetailSensitiveAccessTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name='Engineering', code='ENG')
        self.pos = Position.objects.create(
            title='Developer', department=self.dept, base_salary=0,
        )
        # The manager of `report`
        self.mgr_user = User.objects.create_user(
            email='mgr@example.com', password='pw-test-12345', role='MANAGER',
        )
        self.manager = Employee.objects.create(
            user=self.mgr_user, employee_id='EMP0001', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        # An unrelated manager (not anyone's manager here)
        self.other_mgr_user = User.objects.create_user(
            email='other@example.com', password='pw-test-12345', role='MANAGER',
        )
        self.other_manager = Employee.objects.create(
            user=self.other_mgr_user, employee_id='EMP0002', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        # The employee whose PII is in question
        self.emp_user = User.objects.create_user(
            email='emp@example.com', password='pw-test-12345', role='EMPLOYEE',
        )
        self.report = Employee.objects.create(
            user=self.emp_user, employee_id='EMP0003', department=self.dept,
            position=self.pos, manager=self.manager,
            status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
            pinfl='12345678901234',
        )

    def _can_view_sensitive(self, login_user):
        self.client.force_login(login_user)
        resp = self.client.get(
            reverse('employees:detail', kwargs={'employee_id': self.report.employee_id})
        )
        self.assertEqual(resp.status_code, 200)
        return resp.context['can_view_sensitive']

    def test_direct_manager_can_view_sensitive(self):
        self.assertTrue(self._can_view_sensitive(self.mgr_user))

    def test_unrelated_manager_cannot_view_sensitive(self):
        self.assertFalse(self._can_view_sensitive(self.other_mgr_user))

    def test_self_can_view_sensitive(self):
        self.assertTrue(self._can_view_sensitive(self.emp_user))


class DirectoryAccessTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name='Engineering', code='ENG')
        self.pos = Position.objects.create(title='Dev', department=self.dept, base_salary=0)
        self.emp_user = User.objects.create_user(
            email='emp@example.com', password='pw-test-12345', role='EMPLOYEE',
        )
        self.employee = Employee.objects.create(
            user=self.emp_user, employee_id='EMP0001', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        self.other_user = User.objects.create_user(
            email='other@example.com', password='pw-test-12345', role='EMPLOYEE',
        )
        self.other = Employee.objects.create(
            user=self.other_user, employee_id='EMP0002', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )

    def test_employee_cannot_browse_employee_list(self):
        self.client.force_login(self.emp_user)
        resp = self.client.get(reverse('employees:list'))
        self.assertEqual(resp.status_code, 302)  # bounced by role gate

    def test_employee_cannot_open_other_profile(self):
        self.client.force_login(self.emp_user)
        resp = self.client.get(
            reverse('employees:detail', kwargs={'employee_id': self.other.employee_id})
        )
        self.assertEqual(resp.status_code, 302)

    def test_employee_can_open_own_profile(self):
        self.client.force_login(self.emp_user)
        resp = self.client.get(
            reverse('employees:detail', kwargs={'employee_id': self.employee.employee_id})
        )
        self.assertEqual(resp.status_code, 200)
