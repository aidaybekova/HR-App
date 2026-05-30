"""
Context processors for the employees app.

Injects `has_employee` into every template so the sidebar can hide the
self-scoped links (My Attendance / My Leave / My Reviews / My Payslips)
for users — typically HR Admins — who are not linked to an Employee
profile. Those pages error for such users, so the links must be hidden.
"""

from .models import Employee


def has_employee_profile(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {'has_employee': False}
    return {
        'has_employee': Employee.objects.filter(user=user).exists(),
    }
