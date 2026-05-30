"""
Context processors for the leave app.

Inject 'pending_leave_count' into every template context so the
sidebar can show a small badge next to the Approvals / All Leave links.
"""

from .models import LeaveRequest
from employees.models import Employee


def pending_leave_count(request):
    """
    Returns a dict with:
        - pending_leave_count: number of pending requests visible to this user
          (HR sees all, Manager sees only their direct reports)
        - 0 for everyone else
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {'pending_leave_count': 0}

    if user.is_hr_admin:
        count = LeaveRequest.objects.filter(
            status=LeaveRequest.Status.PENDING,
        ).count()
    elif user.is_manager:
        my_employee = Employee.objects.filter(user=user).first()
        if my_employee:
            count = LeaveRequest.objects.filter(
                status=LeaveRequest.Status.PENDING,
                employee__manager=my_employee,
            ).count()
        else:
            count = 0
    else:
        count = 0

    return {'pending_leave_count': count}