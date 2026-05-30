"""
Regression tests for the performance app.

Covers the bug where my_reviews / team_reviews rendered templates that
did not exist on disk, causing a 500 (TemplateDoesNotExist).
"""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from decimal import Decimal

from employees.models import Department, Position, Employee
from performance.models import ReviewCycle, PerformanceReview, KPI

User = get_user_model()


class ReviewPageRenderTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name='Engineering', code='ENG')
        self.pos = Position.objects.create(
            title='Developer', department=self.dept, base_salary=0,
        )
        self.mgr_user = User.objects.create_user(
            email='mgr@example.com', password='pw-test-12345', role='MANAGER',
        )
        self.manager = Employee.objects.create(
            user=self.mgr_user, employee_id='EMP0001', department=self.dept,
            position=self.pos, status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        self.emp_user = User.objects.create_user(
            email='emp@example.com', password='pw-test-12345', role='EMPLOYEE',
        )
        self.employee = Employee.objects.create(
            user=self.emp_user, employee_id='EMP0002', department=self.dept,
            position=self.pos, manager=self.manager,
            status=Employee.Status.ACTIVE, hire_date=date(2026, 1, 1),
        )
        self.cycle = ReviewCycle.objects.create(
            name='Q2 2026', start_date=date(2026, 4, 1), end_date=date(2026, 6, 30),
            status=ReviewCycle.Status.ACTIVE,
        )
        PerformanceReview.objects.create(cycle=self.cycle, employee=self.employee)

    def test_my_reviews_renders(self):
        self.client.force_login(self.emp_user)
        resp = self.client.get(reverse('performance:my_reviews'))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'performance/my_reviews.html')

    def test_team_reviews_renders_for_manager(self):
        self.client.force_login(self.mgr_user)
        resp = self.client.get(reverse('performance:team_reviews'))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'performance/team_reviews.html')


class OverallScoreTests(TestCase):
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
        self.cycle = ReviewCycle.objects.create(
            name='Q2 2026', start_date=date(2026, 4, 1), end_date=date(2026, 6, 30),
        )
        self.review = PerformanceReview.objects.create(cycle=self.cycle, employee=self.employee)

    def test_deliberate_zero_score_is_counted(self):
        # Two equally-weighted KPIs: one scored 0, one scored 10 -> average 5.
        KPI.objects.create(review=self.review, title='A', weight=50, score=Decimal('0'))
        KPI.objects.create(review=self.review, title='B', weight=50, score=Decimal('10'))
        self.assertEqual(self.review.compute_overall_score(), Decimal('5'))

    def test_unscored_kpi_is_excluded(self):
        # A scored 8, B not scored (NULL) -> average is 8, not dragged down.
        KPI.objects.create(review=self.review, title='A', weight=50, score=Decimal('8'))
        KPI.objects.create(review=self.review, title='B', weight=50, score=None)
        self.assertEqual(self.review.compute_overall_score(), Decimal('8'))
