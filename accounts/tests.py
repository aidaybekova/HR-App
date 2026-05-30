"""
Tests for authentication views:
- logout is POST-only (no forced logout via GET)
- registration is HR-Admin-only (no public self-registration)
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class LogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='u@example.com', password='pw-test-12345', role='EMPLOYEE',
        )

    def test_logout_get_not_allowed(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse('accounts:logout'))
        self.assertEqual(resp.status_code, 405)

    def test_logout_post_works(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('accounts:logout'))
        self.assertEqual(resp.status_code, 302)


class RegistrationAccessTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_user(
            email='hr@example.com', password='pw-test-12345', role='HR_ADMIN',
        )
        self.employee = User.objects.create_user(
            email='emp@example.com', password='pw-test-12345', role='EMPLOYEE',
        )

    def test_anonymous_cannot_register(self):
        resp = self.client.get(reverse('accounts:register'))
        self.assertNotEqual(resp.status_code, 200)  # redirected to login

    def test_plain_employee_cannot_register(self):
        self.client.force_login(self.employee)
        resp = self.client.get(reverse('accounts:register'))
        self.assertEqual(resp.status_code, 302)  # bounced by user_passes_test

    def test_hr_admin_can_open_register(self):
        self.client.force_login(self.hr)
        resp = self.client.get(reverse('accounts:register'))
        self.assertEqual(resp.status_code, 200)
