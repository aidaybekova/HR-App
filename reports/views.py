"""
Reports & Analytics views.

The main `report_dashboard` view runs many aggregations to power the
three-tab dashboard (Workforce + Leave + Attendance). It's HR-Admin-only.

The CSV export views respect the same filters and return downloadable spreadsheets.
"""

import csv
from datetime import date, timedelta
from collections import OrderedDict

from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count, Sum, Q, F, Avg, FloatField
from django.db.models.functions import TruncMonth, TruncDate, Cast
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from employees.models import Department, Employee
from leave.models import LeaveRequest, LeaveType
from attendance.models import AttendanceRecord


def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin


# ===========================================================================
# Helpers
# ===========================================================================

def _get_year_range(year_str):
    """
    Given the 'year' querystring value ('2026', '2025', 'all'),
    return a (start_date, end_date) tuple, or (None, None) for 'all'.
    """
    if not year_str or year_str == 'all':
        return None, None
    try:
        y = int(year_str)
    except ValueError:
        return None, None
    return date(y, 1, 1), date(y, 12, 31)


def _months_back(n=12):
    """
    Return a list of (year, month, label) for the last N months,
    ending with the current month. Used to seed the line/bar charts so
    months with zero data still appear.
    """
    today = date.today()
    months = []
    y, m = today.year, today.month
    for _ in range(n):
        months.append((y, m, date(y, m, 1).strftime('%b %Y')))
        # step back one month
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(months))


def _days_back(n=30):
    """
    Return a list of (date, label) for the last N days ending today.
    Used to seed the daily line chart so days with zero data appear.
    """
    today = date.today()
    return [
        (today - timedelta(days=i), (today - timedelta(days=i)).strftime('%b %d'))
        for i in range(n - 1, -1, -1)
    ]


# ===========================================================================
# Main dashboard view
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def report_dashboard(request):
    """
    HR Admin reports dashboard. Three tabs: Workforce, Leave, Attendance.
    Filters: ?year=YYYY|all, ?department=<id>
    """
    # ---- Filters ----------------------------------------------------------
    today        = date.today()
    year_str     = request.GET.get('year', str(today.year)).strip()
    dept_id_str  = request.GET.get('department', '').strip()
    year_start, year_end = _get_year_range(year_str)

    # Build a base employee + leave queryset honoring the filters.
    emp_qs = Employee.objects.all()
    leave_qs = LeaveRequest.objects.all()
    att_qs = AttendanceRecord.objects.all()

    if dept_id_str:
        try:
            dept_id = int(dept_id_str)
            emp_qs = emp_qs.filter(department_id=dept_id)
            leave_qs = leave_qs.filter(employee__department_id=dept_id)
            att_qs = att_qs.filter(employee__department_id=dept_id)
        except ValueError:
            dept_id_str = ''

    if year_start and year_end:
        leave_qs = leave_qs.filter(
            start_date__lte=year_end,
            end_date__gte=year_start,
        )
        att_qs = att_qs.filter(
            work_date__gte=year_start,
            work_date__lte=year_end,
        )

    # ============================================================
    # WORKFORCE TAB
    # ============================================================

    workforce_total = emp_qs.count()
    workforce_active = emp_qs.filter(status=Employee.Status.ACTIVE).count()

    # Employees on leave today (approved leave covering today)
    on_leave_today_ids = set(
        LeaveRequest.objects
        .filter(
            status=LeaveRequest.Status.APPROVED,
            start_date__lte=today,
            end_date__gte=today,
        )
        .values_list('employee_id', flat=True)
    )
    on_leave_today = sum(1 for e in emp_qs.values_list('id', flat=True) if e in on_leave_today_ids)

    # New hires (last 30 days)
    new_hires = emp_qs.filter(hire_date__gte=today - timedelta(days=30)).count()

    # Departments count (always count globally, not filtered)
    departments_count = Department.objects.filter(is_active=True).count()

    # Average tenure in years (rough: today - hire_date)
    tenures = list(emp_qs.values_list('hire_date', flat=True))
    if tenures:
        days_total = sum((today - hd).days for hd in tenures if hd)
        avg_tenure_years = round(days_total / len(tenures) / 365.25, 1)
    else:
        avg_tenure_years = 0

    # Status distribution (donut)
    status_dist = list(
        emp_qs.values('status').annotate(n=Count('id')).order_by('-n')
    )
    status_label_map = dict(Employee.Status.choices)
    status_dist_data = [
        {'label': str(status_label_map.get(r['status'], r['status'])), 'count': r['n']}
        for r in status_dist
    ]

    # Headcount by department (bar)
    by_dept_qs = (
        Department.objects
        .filter(is_active=True)
        .annotate(n=Count('employees'))
        .order_by('-n')
    )
    by_dept_data = [{'label': d.translated_name, 'count': d.n} for d in by_dept_qs]

    # Gender distribution (donut)
    gender_dist_qs = emp_qs.values('gender').annotate(n=Count('id'))
    gender_label_map = dict(Employee.Gender.choices)
    gender_dist_data = [
        {
            'label': str(gender_label_map.get(r['gender'], r['gender'])) if r['gender'] else _('Not set'),
            'count': r['n'],
        }
        for r in gender_dist_qs if r['n']
    ]

    # Hires per month (last 12 months, bar)
    twelve_months_ago = date(today.year - 1, today.month, 1)
    hires_qs = (
        emp_qs
        .filter(hire_date__gte=twelve_months_ago)
        .annotate(m=TruncMonth('hire_date'))
        .values('m')
        .annotate(n=Count('id'))
    )
    hires_map = {(r['m'].year, r['m'].month): r['n'] for r in hires_qs}
    months_back = _months_back(12)
    hires_by_month = [
        {'label': lbl, 'count': hires_map.get((y, m), 0)}
        for (y, m, lbl) in months_back
    ]

    # Top 5 departments by headcount
    top_departments = by_dept_data[:5]

    # ============================================================
    # LEAVE TAB
    # ============================================================

    leave_total = leave_qs.count()
    leave_pending = leave_qs.filter(status=LeaveRequest.Status.PENDING).count()
    leave_approved = leave_qs.filter(status=LeaveRequest.Status.APPROVED).count()
    leave_rejected = leave_qs.filter(status=LeaveRequest.Status.REJECTED).count()
    leave_cancelled = leave_qs.filter(status=LeaveRequest.Status.CANCELLED).count()

    # Approval rate among decided requests
    decided = leave_approved + leave_rejected
    approval_rate = round((leave_approved / decided) * 100, 1) if decided else 0

    # Total approved days
    total_days_used = leave_qs.filter(
        status=LeaveRequest.Status.APPROVED
    ).aggregate(s=Sum('total_days'))['s'] or 0

    # Status distribution (donut)
    leave_status_data = [
        {'label': str(_('Pending')),   'count': leave_pending},
        {'label': str(_('Approved')),  'count': leave_approved},
        {'label': str(_('Rejected')),  'count': leave_rejected},
        {'label': str(_('Cancelled')), 'count': leave_cancelled},
    ]

    # Approved days by department (bar)
    by_dept_leave_qs = (
        Department.objects
        .filter(is_active=True)
        .annotate(
            days=Sum(
                'employees__leave_requests__total_days',
                filter=Q(employees__leave_requests__status=LeaveRequest.Status.APPROVED),
            )
        )
        .order_by('-days')
    )
    by_dept_leave_data = [
        {'label': d.translated_name, 'count': float(d.days or 0)}
        for d in by_dept_leave_qs
    ]

    # Most-used leave type (by approved days)
    by_type_qs = (
        LeaveType.objects
        .annotate(
            days=Sum(
                'requests__total_days',
                filter=Q(requests__status=LeaveRequest.Status.APPROVED),
            )
        )
        .order_by('-days')
    )
    by_type_data = [
        {'label': lt.name, 'count': float(lt.days or 0), 'color': lt.color}
        for lt in by_type_qs
    ]
    most_used_type = by_type_data[0]['label'] if by_type_data and by_type_data[0]['count'] > 0 else '—'

    # Requests per month (line, last 12 months)
    leave_per_month_qs = (
        leave_qs
        .filter(created_at__gte=twelve_months_ago)
        .annotate(m=TruncMonth('created_at'))
        .values('m')
        .annotate(n=Count('id'))
    )
    leave_month_map = {(r['m'].year, r['m'].month): r['n'] for r in leave_per_month_qs}
    leave_by_month = [
        {'label': lbl, 'count': leave_month_map.get((y, m), 0)}
        for (y, m, lbl) in months_back
    ]

    # Top 5 employees by approved leave days
    top_employees_qs = (
        Employee.objects
        .annotate(
            days=Sum(
                'leave_requests__total_days',
                filter=Q(leave_requests__status=LeaveRequest.Status.APPROVED),
            )
        )
        .filter(days__gt=0)
        .select_related('user', 'department')
        .order_by('-days')[:5]
    )
    top_employees = [
        {
            'name': e.user.full_name,
            'employee_id': e.employee_id,
            'department': e.department.translated_name if e.department else '—',
            'days': float(e.days or 0),
        }
        for e in top_employees_qs
    ]

    # ============================================================
    # ATTENDANCE TAB
    # ============================================================

    # Scope: last 30 days
    thirty_days_ago = today - timedelta(days=30)
    att_30 = att_qs.filter(work_date__gte=thirty_days_ago)

    # Counts by status
    att_present_count = att_30.filter(status__in=[
        AttendanceRecord.Status.PRESENT,
        AttendanceRecord.Status.LATE,
        AttendanceRecord.Status.HALF_DAY,
    ]).count()
    att_absent_count = att_30.filter(status=AttendanceRecord.Status.ABSENT).count()
    att_late_count = att_30.filter(status=AttendanceRecord.Status.LATE).count()
    att_total_count = att_30.count()

    # KPIs
    attendance_rate = (
        round((att_present_count / att_total_count) * 100, 1)
        if att_total_count else 0
    )

    total_hours_30 = att_30.aggregate(s=Sum('hours_worked'))['s'] or 0
    total_late_min = att_30.aggregate(s=Sum('late_minutes'))['s'] or 0
    avg_late_min = (
        round(total_late_min / att_late_count, 1)
        if att_late_count else 0
    )

    # Days with any absence (distinct work_dates having at least one absent record)
    days_with_absences = (
        att_30.filter(status=AttendanceRecord.Status.ABSENT)
        .values('work_date').distinct().count()
    )

    # Status distribution (donut)
    att_status_qs = (
        att_30.values('status').annotate(n=Count('id')).order_by('-n')
    )
    att_status_label = dict(AttendanceRecord.Status.choices)
    att_status_data = [
        {'label': str(att_status_label.get(r['status'], r['status'])), 'count': r['n']}
        for r in att_status_qs
    ]

    # Avg hours by department (bar, last 30 days)
    avg_hours_by_dept_qs = (
        Department.objects
        .filter(is_active=True)
        .annotate(
            avg_h=Avg(
                'employees__attendance_records__hours_worked',
                filter=Q(
                    employees__attendance_records__work_date__gte=thirty_days_ago,
                    employees__attendance_records__hours_worked__gt=0,
                ),
            )
        )
        .order_by('-avg_h')
    )
    avg_hours_by_dept_data = [
        {'label': d.translated_name, 'count': round(float(d.avg_h or 0), 2)}
        for d in avg_hours_by_dept_qs
    ]

    # Late minutes by department (bar)
    late_by_dept_qs = (
        Department.objects
        .filter(is_active=True)
        .annotate(
            late=Sum(
                'employees__attendance_records__late_minutes',
                filter=Q(employees__attendance_records__work_date__gte=thirty_days_ago),
            )
        )
        .order_by('-late')
    )
    late_by_dept_data = [
        {'label': d.translated_name, 'count': int(d.late or 0)}
        for d in late_by_dept_qs
    ]

    # Daily attendance rate over last 30 days (line)
    # For each day: (present + late + half_day) / total_records that day
    daily_qs = (
        att_30.values('work_date')
        .annotate(
            total=Count('id'),
            present=Count('id', filter=Q(status__in=[
                AttendanceRecord.Status.PRESENT,
                AttendanceRecord.Status.LATE,
                AttendanceRecord.Status.HALF_DAY,
            ])),
        )
    )
    daily_map = {r['work_date']: r for r in daily_qs}
    days_back = _days_back(30)
    daily_rate_data = []
    for d, lbl in days_back:
        r = daily_map.get(d)
        if r and r['total']:
            rate = round((r['present'] / r['total']) * 100, 1)
        else:
            rate = 0
        daily_rate_data.append({'label': lbl, 'count': rate})

    # Top 5 employees with most late minutes (last 30 days)
    top_late_qs = (
        Employee.objects
        .annotate(
            late=Sum(
                'attendance_records__late_minutes',
                filter=Q(attendance_records__work_date__gte=thirty_days_ago),
            )
        )
        .filter(late__gt=0)
        .select_related('user', 'department')
        .order_by('-late')[:5]
    )
    top_late = [
        {
            'name': e.user.full_name,
            'employee_id': e.employee_id,
            'department': e.department.translated_name if e.department else '—',
            'late': int(e.late or 0),
        }
        for e in top_late_qs
    ]

    # ============================================================
    # Filter dropdown choices
    # ============================================================

    departments_for_filter = Department.objects.filter(is_active=True).order_by('name')
    # Build year choices: this year, previous 4 years, and 'all'
    year_choices = [str(today.year - i) for i in range(0, 5)]

    context = {
        # filters
        'selected_year': year_str,
        'selected_dept': dept_id_str,
        'year_choices': year_choices,
        'departments_for_filter': departments_for_filter,

        # workforce
        'workforce_total': workforce_total,
        'workforce_active': workforce_active,
        'on_leave_today': on_leave_today,
        'new_hires': new_hires,
        'departments_count': departments_count,
        'avg_tenure_years': avg_tenure_years,
        'status_dist_data': status_dist_data,
        'by_dept_data': by_dept_data,
        'gender_dist_data': gender_dist_data,
        'hires_by_month': hires_by_month,
        'top_departments': top_departments,

        # leave
        'leave_total': leave_total,
        'leave_pending': leave_pending,
        'leave_approved': leave_approved,
        'approval_rate': approval_rate,
        'total_days_used': float(total_days_used),
        'most_used_type': most_used_type,
        'leave_status_data': leave_status_data,
        'by_dept_leave_data': by_dept_leave_data,
        'by_type_data': by_type_data,
        'leave_by_month': leave_by_month,
        'top_employees': top_employees,

        # attendance (last 30 days)
        'attendance_rate': attendance_rate,
        'total_hours_30': float(total_hours_30),
        'total_late_min': int(total_late_min),
        'avg_late_min': avg_late_min,
        'days_with_absences': days_with_absences,
        'att_total_count': att_total_count,
        'att_late_count': att_late_count,
        'att_absent_count': att_absent_count,
        'att_status_data': att_status_data,
        'avg_hours_by_dept_data': avg_hours_by_dept_data,
        'late_by_dept_data': late_by_dept_data,
        'daily_rate_data': daily_rate_data,
        'top_late': top_late,
    }
    return render(request, 'reports/index.html', context)


# ===========================================================================
# CSV exports
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def export_employees_csv(request):
    """Download a CSV of all employees (HR Admin only)."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = (
        f'attachment; filename="employees_{date.today().isoformat()}.csv"'
    )
    # UTF-8 BOM so Excel opens it cleanly with Cyrillic characters
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow([
        'Employee ID', 'First Name', 'Last Name', 'Email', 'Phone', 'Role',
        'Department', 'Position', 'Manager', 'Status',
        'Hire Date', 'PINFL', 'STIR', 'Viloyat', 'Tuman',
        'Date of Birth', 'Gender',
    ])

    employees = Employee.objects.select_related(
        'user', 'department', 'position', 'manager__user'
    ).order_by('employee_id')

    for e in employees:
        writer.writerow([
            e.employee_id,
            e.user.first_name,
            e.user.last_name,
            e.user.email,
            e.user.phone,
            e.user.get_role_display(),
            e.department.name if e.department else '',
            e.position.title if e.position else '',
            e.manager.user.full_name if e.manager else '',
            e.get_status_display(),
            e.hire_date.isoformat() if e.hire_date else '',
            e.pinfl or '',
            e.stir or '',
            e.viloyat or '',
            e.tuman or '',
            e.date_of_birth.isoformat() if e.date_of_birth else '',
            e.get_gender_display() if e.gender else '',
        ])

    return response


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def export_leave_csv(request):
    """Download a CSV of all leave requests (HR Admin only)."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = (
        f'attachment; filename="leave_requests_{date.today().isoformat()}.csv"'
    )
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow([
        'Request ID', 'Employee ID', 'Employee Name', 'Department',
        'Leave Type', 'Start Date', 'End Date', 'Days',
        'Status', 'Reason', 'Decided By', 'Decided At',
        'Submitted', 'Comment',
    ])

    requests = LeaveRequest.objects.select_related(
        'employee__user', 'employee__department', 'leave_type', 'approver'
    ).order_by('-created_at')

    for r in requests:
        writer.writerow([
            r.pk,
            r.employee.employee_id,
            r.employee.user.full_name,
            r.employee.department.name if r.employee.department else '',
            r.leave_type.name,
            r.start_date.isoformat(),
            r.end_date.isoformat(),
            float(r.total_days),
            r.get_status_display(),
            r.reason or '',
            r.approver.full_name if r.approver else '',
            r.decided_at.isoformat() if r.decided_at else '',
            r.created_at.date().isoformat(),
            r.decision_comment or '',
        ])

    return response