"""
Views for the leave app.
"""

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from django.contrib.auth import get_user_model

from employees.models import Department, Employee
from notifications.models import Notification
from notifications.utils import create_notification, create_notifications_bulk
from .forms import LeaveRequestForm
from .models import LeaveType, LeaveBalance, LeaveRequest

User = get_user_model()


def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin


def _is_manager_or_hr(user):
    return user.is_authenticated and (user.is_hr_admin or user.is_manager)


# ===========================================================================
# Personal — My Leave
# ===========================================================================

@login_required
def my_leave(request):
    """
    My leave dashboard:
    - Balance cards per leave type for the current year
    - Pending requests
    - History (approved / rejected / cancelled)
    """
    user = request.user
    year = date.today().year

    employee = Employee.objects.filter(user=user).first()

    balances = []
    pending = []
    history = []
    no_employee = False

    if employee:
        balances = list(
            LeaveBalance.objects
            .select_related('leave_type')
            .filter(employee=employee, year=year)
            .order_by('leave_type__name')
        )
        requests_qs = (
            LeaveRequest.objects
            .select_related('leave_type', 'approver')
            .filter(employee=employee)
            .order_by('-created_at')
        )
        pending = [r for r in requests_qs if r.is_pending]
        history = [r for r in requests_qs if not r.is_pending]
    else:
        no_employee = True

    context = {
        'employee': employee,
        'no_employee': no_employee,
        'year': year,
        'balances': balances,
        'pending': pending,
        'history': history,
    }
    return render(request, 'leave/my_leave.html', context)


# ===========================================================================
# Request Leave
# ===========================================================================

@login_required
def request_leave(request):
    """Submit a new leave request."""
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        messages.error(
            request,
            _('Your account is not linked to an Employee profile. Please contact HR.'),
        )
        return redirect('leave:my_leave')

    if request.method == 'POST':
        form = LeaveRequestForm(request.POST, employee=employee)
        if form.is_valid():
            leave_request = form.save()

            # --- NOTIFICATION: tell the manager, or all HR admins if the
            # employee has no manager (so requests never sit unseen) ---
            detail_url = reverse('leave:detail', kwargs={'pk': leave_request.pk})
            notif_title = _('New leave request from %(name)s') % {
                'name': employee.user.full_name,
            }
            notif_message = _('%(type)s · %(start)s → %(end)s · %(days)s day(s)') % {
                'type': leave_request.leave_type.name,
                'start': leave_request.start_date.strftime('%b %d'),
                'end': leave_request.end_date.strftime('%b %d'),
                'days': leave_request.total_days,
            }
            if employee.manager:
                create_notification(
                    recipient=employee.manager.user,
                    title=notif_title,
                    message=notif_message,
                    kind=Notification.Kind.INFO,
                    link=detail_url,
                )
            else:
                hr_admins = User.objects.filter(role='HR_ADMIN', is_active=True)
                create_notifications_bulk(
                    recipients=hr_admins,
                    title=notif_title,
                    message=notif_message,
                    kind=Notification.Kind.INFO,
                    link=detail_url,
                )

            messages.success(
                request,
                _('Leave request submitted ({days} day(s)). '
                  'Your manager will review it soon.').format(
                    days=leave_request.total_days,
                ),
            )
            return redirect('leave:my_leave')
    else:
        form = LeaveRequestForm(employee=employee)

    context = {
        'form': form,
        'employee': employee,
    }
    return render(request, 'leave/request_leave.html', context)


# ===========================================================================
# Cancel Leave (own request, while still pending)
# ===========================================================================

@login_required
@require_POST
def cancel_leave(request, pk):
    """
    Cancel your own pending leave request.
    - Only the requester can cancel
    - Only while still PENDING
    """
    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related('employee__manager__user'),
        pk=pk,
    )

    if not leave_request.can_be_cancelled_by(request.user):
        messages.error(
            request,
            _("You can't cancel this request."),
        )
        return redirect('leave:my_leave')

    leave_request.status = LeaveRequest.Status.CANCELLED
    leave_request.decided_at = timezone.now()
    leave_request.save(update_fields=['status', 'decided_at', 'updated_at'])

    # --- NOTIFICATION: tell the manager that the employee cancelled ---
    employee = leave_request.employee
    if employee.manager:
        detail_url = reverse('leave:detail', kwargs={'pk': leave_request.pk})
        create_notification(
            recipient=employee.manager.user,
            title=_('%(name)s cancelled their leave request') % {
                'name': employee.user.full_name,
            },
            message=_('%(type)s · %(start)s → %(end)s') % {
                'type': leave_request.leave_type.name,
                'start': leave_request.start_date.strftime('%b %d'),
                'end': leave_request.end_date.strftime('%b %d'),
            },
            kind=Notification.Kind.WARNING,
            link=detail_url,
        )

    messages.success(request, _('Leave request cancelled.'))
    return redirect('leave:my_leave')


# ===========================================================================
# Leave Detail
# ===========================================================================

@login_required
def leave_detail(request, pk):
    """
    Detail page for a single leave request.
    Visible to: the requester, their manager, or HR Admins.
    """
    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related(
            'employee__user',
            'employee__department',
            'employee__position',
            'employee__manager__user',
            'leave_type',
            'approver',
        ),
        pk=pk,
    )

    user = request.user
    is_self = (leave_request.employee.user_id == user.id)
    is_manager = (
        leave_request.employee.manager
        and leave_request.employee.manager.user_id == user.id
    )

    if not (is_self or is_manager or user.is_hr_admin):
        messages.error(request, _("You don't have permission to view this request."))
        return redirect('leave:my_leave')

    # Can the current user approve/reject this request right here?
    can_decide = (
        leave_request.is_pending
        and (is_manager or user.is_hr_admin)
    )

    context = {
        'leave_request': leave_request,
        'is_self': is_self,
        'is_manager': is_manager,
        'can_decide': can_decide,
    }
    return render(request, 'leave/leave_detail.html', context)


# ===========================================================================
# Approval Inbox (Manager + HR)
# ===========================================================================

@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def approval_inbox(request):
    """
    Pending requests waiting on the current user's decision.

    - Manager: requests from employees who report to them.
    - HR Admin: all pending requests across the organization.
    """
    user = request.user

    qs = (
        LeaveRequest.objects
        .select_related('employee__user', 'employee__department', 'leave_type')
        .filter(status=LeaveRequest.Status.PENDING)
        .order_by('start_date')
    )

    if user.is_hr_admin:
        pending_requests = qs
    else:
        my_employee = Employee.objects.filter(user=user).first()
        if my_employee:
            pending_requests = qs.filter(employee__manager=my_employee)
        else:
            pending_requests = qs.none()

    context = {
        'pending_requests': pending_requests,
        'total_count': pending_requests.count(),
    }
    return render(request, 'leave/inbox.html', context)


@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
@require_POST
def approve_leave(request, pk):
    """
    Approve a pending leave request.
    - Verifies permission via model.can_be_approved_by()
    - Decrements LeaveBalance atomically
    """
    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related('employee__user', 'leave_type'),
        pk=pk,
    )

    if not leave_request.can_be_approved_by(request.user):
        messages.error(request, _("You're not allowed to approve this request."))
        return redirect('leave:inbox')

    # Re-check the balance at approval time — it may have changed since the
    # request was submitted (other requests approved in the meantime).
    # Approving past the remaining balance would push used_days negative.
    balance = LeaveBalance.objects.filter(
        employee=leave_request.employee,
        leave_type=leave_request.leave_type,
        year=leave_request.start_date.year,
    ).first()
    if balance and leave_request.total_days > balance.remaining_days:
        messages.error(
            request,
            _("Can't approve: %(name)s only has %(rem)s day(s) of %(type)s "
              "remaining (request is %(req)s day(s)).") % {
                'name': leave_request.employee.user.full_name,
                'rem': balance.remaining_days,
                'type': leave_request.leave_type.name,
                'req': leave_request.total_days,
            },
        )
        return redirect('leave:inbox')

    comment = request.POST.get('decision_comment', '').strip()

    with transaction.atomic():
        leave_request.status = LeaveRequest.Status.APPROVED
        leave_request.approver = request.user
        leave_request.decided_at = timezone.now()
        leave_request.decision_comment = comment
        leave_request.save()

        if balance:
            balance.used_days = F('used_days') + leave_request.total_days
            balance.save(update_fields=['used_days'])

    # --- NOTIFICATION: tell the employee the request was approved ---
    detail_url = reverse('leave:detail', kwargs={'pk': leave_request.pk})
    create_notification(
        recipient=leave_request.employee.user,
        title=_('Your leave request was approved'),
        message=_('%(type)s · %(start)s → %(end)s · %(days)s day(s)') % {
            'type': leave_request.leave_type.name,
            'start': leave_request.start_date.strftime('%b %d'),
            'end': leave_request.end_date.strftime('%b %d'),
            'days': leave_request.total_days,
        },
        kind=Notification.Kind.SUCCESS,
        link=detail_url,
    )

    messages.success(
        request,
        _('Approved leave request for {name} ({days} day(s)).').format(
            name=leave_request.employee.user.full_name,
            days=leave_request.total_days,
        ),
    )
    return redirect('leave:inbox')


@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
@require_POST
def reject_leave(request, pk):
    """Reject a pending leave request. No balance change."""
    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related('employee__user', 'leave_type'),
        pk=pk,
    )

    if not leave_request.can_be_approved_by(request.user):
        messages.error(request, _("You're not allowed to reject this request."))
        return redirect('leave:inbox')

    comment = request.POST.get('decision_comment', '').strip()

    leave_request.status = LeaveRequest.Status.REJECTED
    leave_request.approver = request.user
    leave_request.decided_at = timezone.now()
    leave_request.decision_comment = comment
    leave_request.save()

    # --- NOTIFICATION: tell the employee the request was rejected ---
    detail_url = reverse('leave:detail', kwargs={'pk': leave_request.pk})
    create_notification(
        recipient=leave_request.employee.user,
        title=_('Your leave request was rejected'),
        message=_('%(type)s · %(start)s → %(end)s') % {
            'type': leave_request.leave_type.name,
            'start': leave_request.start_date.strftime('%b %d'),
            'end': leave_request.end_date.strftime('%b %d'),
        },
        kind=Notification.Kind.ERROR,
        link=detail_url,
    )

    messages.success(
        request,
        _('Rejected leave request for {name}.').format(
            name=leave_request.employee.user.full_name,
        ),
    )
    return redirect('leave:inbox')


# ===========================================================================
# All Leave (HR-wide view)
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def all_leave(request):
    """
    HR-wide view of all leave requests across the organization.
    Filterable by status, leave type, department, employee, date range.
    """
    qs = (
        LeaveRequest.objects
        .select_related(
            'employee__user',
            'employee__department',
            'employee__position',
            'leave_type',
            'approver',
        )
        .all()
    )

    # ---- Filters from query string ----------------------------------------
    q             = request.GET.get('q', '').strip()
    status        = request.GET.get('status', '').strip()
    leave_type_id = request.GET.get('leave_type', '').strip()
    dept_id       = request.GET.get('department', '').strip()
    date_from     = request.GET.get('from', '').strip()
    date_to       = request.GET.get('to', '').strip()

    if q:
        qs = qs.filter(
            Q(employee__user__first_name__icontains=q) |
            Q(employee__user__last_name__icontains=q) |
            Q(employee__employee_id__icontains=q) |
            Q(reason__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if leave_type_id:
        qs = qs.filter(leave_type_id=leave_type_id)
    if dept_id:
        qs = qs.filter(employee__department_id=dept_id)
    if date_from:
        qs = qs.filter(end_date__gte=date_from)
    if date_to:
        qs = qs.filter(start_date__lte=date_to)

    qs = qs.order_by('-created_at')

    # ---- Stats for the top cards ------------------------------------------
    by_status = dict(
        LeaveRequest.objects
        .values_list('status')
        .annotate(c=Count('id'))
    )

    # ---- For filter dropdowns ---------------------------------------------
    leave_types  = LeaveType.objects.filter(is_active=True).order_by('name')
    departments  = Department.objects.filter(is_active=True).order_by('name')
    status_choices = LeaveRequest.Status.choices

    context = {
        'requests':         qs,
        'total_count':      qs.count(),
        'pending_count':    by_status.get('PENDING', 0),
        'approved_count':   by_status.get('APPROVED', 0),
        'rejected_count':   by_status.get('REJECTED', 0),
        'cancelled_count':  by_status.get('CANCELLED', 0),
        'leave_types':      leave_types,
        'departments':      departments,
        'status_choices':   status_choices,
        'q':                q,
        'selected_status':  status,
        'selected_type':    leave_type_id,
        'selected_dept':    dept_id,
        'date_from':        date_from,
        'date_to':          date_to,
    }
    return render(request, 'leave/all_leave.html', context)