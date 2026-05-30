"""
Attendance views.

- my_attendance: personal page with clock button, week grid, history
- clock_in / clock_out: POST endpoints
- team_attendance: manager view of their direct reports
- all_attendance: HR-wide view with filters
- export_csv: HR CSV download
"""

import csv
from datetime import date, timedelta, datetime
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q, Sum, Count, Avg, F
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from employees.models import Department, Employee
from leave.models import LeaveRequest
from .models import AttendanceRecord, WorkSchedule


def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin


def _is_manager_or_hr(user):
    return user.is_authenticated and (user.is_hr_admin or user.is_manager)


# ===========================================================================
# Helpers
# ===========================================================================

def _get_or_create_today_record(employee, today=None):
    """Get (or create) today's attendance record for this employee."""
    if today is None:
        today = timezone.localdate()
    record, _created = AttendanceRecord.objects.get_or_create(
        employee=employee,
        work_date=today,
        defaults={'status': AttendanceRecord.Status.ABSENT},
    )
    return record


def _is_on_approved_leave(employee, day):
    """True if this employee has approved leave covering `day`."""
    return LeaveRequest.objects.filter(
        employee=employee,
        status=LeaveRequest.Status.APPROVED,
        start_date__lte=day,
        end_date__gte=day,
    ).exists()


# ===========================================================================
# Personal — My Attendance
# ===========================================================================

@login_required
def my_attendance(request):
    """
    Personal attendance dashboard:
    - Today's status / clock button
    - This week's grid
    - Last 30 days history
    """
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        messages.error(
            request,
            _('Your account is not linked to an Employee profile. Please contact HR.'),
        )
        return redirect('employees:home')

    today = timezone.localdate()
    schedule = WorkSchedule.get_active()

    # Today's record
    today_record = AttendanceRecord.objects.filter(
        employee=employee, work_date=today,
    ).first()

    on_leave_today = _is_on_approved_leave(employee, today)

    # This week (Mon..Sun)
    week_start = today - timedelta(days=today.weekday())
    week_records = {
        r.work_date: r for r in AttendanceRecord.objects.filter(
            employee=employee,
            work_date__gte=week_start,
            work_date__lte=week_start + timedelta(days=6),
        )
    }
    week_days = []
    for i in range(7):
        d = week_start + timedelta(days=i)
        r = week_records.get(d)
        week_days.append({
            'date': d,
            'is_today': d == today,
            'is_future': d > today,
            'record': r,
            'hours': float(r.hours_worked) if r else 0,
            'status': r.status if r else None,
            'on_leave': _is_on_approved_leave(employee, d),
        })

    # Last 30 days history (excluding today, newest first)
    history = (
        AttendanceRecord.objects
        .filter(
            employee=employee,
            work_date__lt=today,
            work_date__gte=today - timedelta(days=30),
        )
        .order_by('-work_date')
    )

    # Summary stats for the last 30 days
    summary = history.aggregate(
        total_hours=Sum('hours_worked'),
        total_late_min=Sum('late_minutes'),
        days_present=Count('id', filter=Q(status__in=[
            AttendanceRecord.Status.PRESENT,
            AttendanceRecord.Status.LATE,
            AttendanceRecord.Status.HALF_DAY,
        ])),
        days_absent=Count('id', filter=Q(status=AttendanceRecord.Status.ABSENT)),
    )

    context = {
        'employee': employee,
        'today': today,
        'schedule': schedule,
        'today_record': today_record,
        'on_leave_today': on_leave_today,
        'week_days': week_days,
        'history': history,
        'summary': summary,
        'expected_hours': schedule.expected_hours,
    }
    return render(request, 'attendance/my_attendance.html', context)


@login_required
@require_POST
def clock_in(request):
    """Record clock-in for today."""
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        messages.error(request, _('No Employee profile found.'))
        return redirect('attendance:my_attendance')

    today = timezone.localdate()

    if _is_on_approved_leave(employee, today):
        messages.error(request, _("You're on approved leave today; you can't clock in."))
        return redirect('attendance:my_attendance')

    record = _get_or_create_today_record(employee, today)

    if record.clock_in:
        messages.info(request, _('You already clocked in today.'))
        return redirect('attendance:my_attendance')

    record.clock_in = timezone.now()
    record.compute_hours_and_status()
    record.save()

    messages.success(
        request,
        _('Clocked in at %(t)s.') % {'t': timezone.localtime(record.clock_in).strftime('%H:%M')},
    )
    return redirect('attendance:my_attendance')


@login_required
@require_POST
def clock_out(request):
    """Record clock-out for today."""
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        messages.error(request, _('No Employee profile found.'))
        return redirect('attendance:my_attendance')

    today = timezone.localdate()
    record = AttendanceRecord.objects.filter(
        employee=employee, work_date=today,
    ).first()

    if not record or not record.clock_in:
        messages.error(request, _("You haven't clocked in yet."))
        return redirect('attendance:my_attendance')

    if record.clock_out:
        messages.info(request, _('You already clocked out today.'))
        return redirect('attendance:my_attendance')

    record.clock_out = timezone.now()
    record.compute_hours_and_status()
    record.save()

    messages.success(
        request,
        _('Clocked out. Total: %(h)s hours.') % {'h': record.hours_worked},
    )
    return redirect('attendance:my_attendance')


# ===========================================================================
# Manager — Team Attendance
# ===========================================================================

@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def team_attendance(request):
    """
    Manager view: live snapshot of direct reports today.
    HR Admins see everyone.
    """
    today = timezone.localdate()
    user = request.user

    if user.is_hr_admin:
        team = Employee.objects.select_related('user', 'department', 'position').all()
    else:
        my_employee = Employee.objects.filter(user=user).first()
        team = (
            Employee.objects
            .select_related('user', 'department', 'position')
            .filter(manager=my_employee)
            if my_employee else Employee.objects.none()
        )

    # Today's records keyed by employee_id
    records_today = {
        r.employee_id: r for r in AttendanceRecord.objects.filter(work_date=today, employee__in=team)
    }
    on_leave_ids = set(
        LeaveRequest.objects.filter(
            status=LeaveRequest.Status.APPROVED,
            start_date__lte=today,
            end_date__gte=today,
            employee__in=team,
        ).values_list('employee_id', flat=True)
    )

    rows = []
    for emp in team:
        r = records_today.get(emp.id)
        on_leave = emp.id in on_leave_ids
        if on_leave:
            display_status = 'ON_LEAVE'
        elif r and r.clock_in:
            display_status = r.status
        else:
            display_status = 'NOT_IN'
        rows.append({
            'employee': emp,
            'record': r,
            'on_leave': on_leave,
            'display_status': display_status,
        })

    # Sort: clocked-in first, then late, then not-in, then on-leave
    order = {'PRESENT': 0, 'LATE': 1, 'HALF_DAY': 2, 'NOT_IN': 3, 'ABSENT': 4, 'ON_LEAVE': 5}
    rows.sort(key=lambda x: order.get(x['display_status'], 99))

    # Stats
    total = len(rows)
    present_count = sum(1 for r in rows if r['display_status'] in ('PRESENT', 'LATE', 'HALF_DAY'))
    late_count = sum(1 for r in rows if r['display_status'] == 'LATE')
    on_leave_count = sum(1 for r in rows if r['display_status'] == 'ON_LEAVE')
    absent_count = sum(1 for r in rows if r['display_status'] in ('ABSENT', 'NOT_IN'))

    context = {
        'today': today,
        'rows': rows,
        'total': total,
        'present_count': present_count,
        'late_count': late_count,
        'on_leave_count': on_leave_count,
        'absent_count': absent_count,
    }
    return render(request, 'attendance/team.html', context)


# ===========================================================================
# HR — All Attendance
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def all_attendance(request):
    """HR-wide attendance log with filters."""
    qs = (
        AttendanceRecord.objects
        .select_related('employee__user', 'employee__department')
    )

    q          = request.GET.get('q', '').strip()
    dept_id    = request.GET.get('department', '').strip()
    status     = request.GET.get('status', '').strip()
    date_from  = request.GET.get('from', '').strip()
    date_to    = request.GET.get('to', '').strip()

    if q:
        qs = qs.filter(
            Q(employee__user__first_name__icontains=q) |
            Q(employee__user__last_name__icontains=q) |
            Q(employee__employee_id__icontains=q)
        )
    if dept_id:
        qs = qs.filter(employee__department_id=dept_id)
    if status:
        qs = qs.filter(status=status)
    if date_from:
        qs = qs.filter(work_date__gte=date_from)
    if date_to:
        qs = qs.filter(work_date__lte=date_to)

    qs = qs.order_by('-work_date', 'employee__user__first_name')

    # Stats for the top cards
    today = timezone.localdate()
    today_records = AttendanceRecord.objects.filter(work_date=today)
    stats = {
        'total_today': today_records.count(),
        'present_today': today_records.filter(status__in=[
            AttendanceRecord.Status.PRESENT,
            AttendanceRecord.Status.LATE,
            AttendanceRecord.Status.HALF_DAY,
        ]).count(),
        'late_today': today_records.filter(status=AttendanceRecord.Status.LATE).count(),
        'absent_today': today_records.filter(status=AttendanceRecord.Status.ABSENT).count(),
    }

    context = {
        'records': qs[:200],   # cap to 200 for speed; users can filter to narrow
        'total_count': qs.count(),
        'departments': Department.objects.filter(is_active=True).order_by('name'),
        'status_choices': AttendanceRecord.Status.choices,
        'q': q,
        'selected_dept': dept_id,
        'selected_status': status,
        'date_from': date_from,
        'date_to': date_to,
        'stats': stats,
    }
    return render(request, 'attendance/all.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def export_csv(request):
    """Download attendance log as CSV (respects filters)."""
    qs = AttendanceRecord.objects.select_related(
        'employee__user', 'employee__department'
    ).order_by('-work_date')

    dept_id    = request.GET.get('department', '').strip()
    status     = request.GET.get('status', '').strip()
    date_from  = request.GET.get('from', '').strip()
    date_to    = request.GET.get('to', '').strip()
    if dept_id:    qs = qs.filter(employee__department_id=dept_id)
    if status:     qs = qs.filter(status=status)
    if date_from:  qs = qs.filter(work_date__gte=date_from)
    if date_to:    qs = qs.filter(work_date__lte=date_to)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = (
        f'attachment; filename="attendance_{date.today().isoformat()}.csv"'
    )
    response.write('\ufeff')  # BOM for Excel

    writer = csv.writer(response)
    writer.writerow([
        'Date', 'Employee ID', 'Employee Name', 'Department',
        'Clock In', 'Clock Out', 'Hours', 'Late Minutes', 'Status', 'Notes',
    ])

    for r in qs:
        writer.writerow([
            r.work_date.isoformat(),
            r.employee.employee_id,
            r.employee.user.full_name,
            r.employee.department.name if r.employee.department else '',
            timezone.localtime(r.clock_in).strftime('%H:%M') if r.clock_in else '',
            timezone.localtime(r.clock_out).strftime('%H:%M') if r.clock_out else '',
            float(r.hours_worked),
            r.late_minutes,
            r.get_status_display(),
            r.notes or '',
        ])

    return response