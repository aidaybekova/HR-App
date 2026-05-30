from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .forms import EmployeeCreateForm, EmployeeEditForm, DepartmentCreateForm, PositionCreateForm
from .models import Department, Employee, Position


def _is_hr_admin(user):
    """Helper for the @user_passes_test decorator."""
    return user.is_authenticated and user.is_hr_admin


def _is_manager_or_hr(user):
    """The directory (employees / departments / positions) is team/all-scoped,
    so it's restricted to Managers and HR Admins — not plain employees."""
    return user.is_authenticated and (user.is_hr_admin or user.is_manager)


@login_required
def home(request):
    """Dashboard - different content depending on the user's role."""
    user = request.user
    today = timezone.now().date()
    thirty_days_ago = today - timedelta(days=30)

    # ---- Top-level stats ---------------------------------------------------
    total_employees = Employee.objects.count()
    active_employees = Employee.objects.filter(
        status=Employee.Status.ACTIVE
    ).count()
    total_departments = Department.objects.filter(is_active=True).count()
    recent_hires_count = Employee.objects.filter(
        hire_date__gte=thirty_days_ago
    ).count()

    # ---- Employees by department -------------------------------------------
    by_department = (
        Department.objects
        .annotate(emp_count=Count('employees'))
        .order_by('-emp_count', 'name')
    )
    max_dept_count = max((d.emp_count for d in by_department), default=1) or 1

    # ---- Employees by status -----------------------------------------------
    by_status_qs = (
        Employee.objects
        .values('status')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    status_labels = dict(Employee.Status.choices)
    by_status = [
        {'label': status_labels.get(row['status'], row['status']),
         'code': row['status'],
         'count': row['count']}
        for row in by_status_qs
    ]

    # ---- Recent hires (last 5) ---------------------------------------------
    recent_hires = (
        Employee.objects
        .select_related('user', 'department', 'position')
        .order_by('-hire_date')[:5]
    )

    # ---- Personal data for the current user --------------------------------
    my_employee = Employee.objects.select_related(
        'department', 'position', 'manager__user'
    ).filter(user=user).first()

    # ---- For Manager: their direct reports ---------------------------------
    direct_reports = []
    if my_employee and user.is_manager:
        direct_reports = (
            Employee.objects
            .select_related('user', 'position')
            .filter(manager=my_employee)
            .order_by('user__first_name')
        )

    context = {
        'total_employees': total_employees,
        'active_employees': active_employees,
        'total_departments': total_departments,
        'recent_hires_count': recent_hires_count,
        'by_department': by_department,
        'max_dept_count': max_dept_count,
        'by_status': by_status,
        'recent_hires': recent_hires,
        'my_employee': my_employee,
        'direct_reports': direct_reports,
    }
    return render(request, 'employees/home.html', context)


@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def employee_list(request):
    """List of all employees with search, filter, sort, pagination."""
    qs = (
        Employee.objects
        .select_related('user', 'department', 'position', 'manager__user')
        .all()
    )

    # ---- Filters from query string -----------------------------------------
    q = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()
    status = request.GET.get('status', '').strip()
    gender = request.GET.get('gender', '').strip()
    sort = request.GET.get('sort', 'employee_id').strip()

    if q:
        qs = qs.filter(
            Q(employee_id__icontains=q) |
            Q(user__first_name__icontains=q) |
            Q(user__last_name__icontains=q) |
            Q(user__email__icontains=q) |
            Q(pinfl__icontains=q)
        )
    if dept_id:
        qs = qs.filter(department_id=dept_id)
    if status:
        qs = qs.filter(status=status)
    if gender:
        qs = qs.filter(gender=gender)

    # ---- Sorting -----------------------------------------------------------
    valid_sorts = {
        'employee_id':      'employee_id',
        '-employee_id':     '-employee_id',
        'name':             'user__first_name',
        '-name':            '-user__first_name',
        'hire_date':        'hire_date',
        '-hire_date':       '-hire_date',
        'department':       'department__name',
    }
    qs = qs.order_by(valid_sorts.get(sort, 'employee_id'))

    # ---- Pagination --------------------------------------------------------
    paginator = Paginator(qs, 12)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # ---- For filter dropdowns ----------------------------------------------
    departments = Department.objects.filter(is_active=True).order_by('name')
    status_choices = Employee.Status.choices
    gender_choices = Employee.Gender.choices

    context = {
        'page_obj': page_obj,
        'employees': page_obj.object_list,
        'total_count': paginator.count,
        'departments': departments,
        'status_choices': status_choices,
        'gender_choices': gender_choices,
        'q': q,
        'selected_dept': dept_id,
        'selected_status': status,
        'selected_gender': gender,
        'selected_sort': sort,
    }
    return render(request, 'employees/list.html', context)


@login_required
def employee_detail(request, employee_id):
    """Show one employee's full profile."""
    employee = get_object_or_404(
        Employee.objects.select_related(
            'user', 'department', 'position', 'manager__user'
        ),
        employee_id=employee_id,
    )

    user = request.user
    is_self = (employee.user_id == user.id)
    # A manager may only see sensitive PII for their OWN direct reports —
    # not for every employee in the company.
    is_direct_manager = bool(employee.manager and employee.manager.user_id == user.id)

    # Plain employees are self-scoped: they may only open their own profile.
    if not (user.is_hr_admin or user.is_manager or is_self or is_direct_manager):
        messages.error(request, _("You don't have permission to view this profile."))
        return redirect('employees:home')

    can_view_sensitive = user.is_hr_admin or is_self or is_direct_manager

    direct_reports = (
        Employee.objects
        .select_related('user', 'position')
        .filter(manager=employee)
        .order_by('user__first_name')
    )

    context = {
        'employee': employee,
        'is_self': is_self,
        'can_view_sensitive': can_view_sensitive,
        'direct_reports': direct_reports,
    }
    return render(request, 'employees/detail.html', context)


def _next_employee_id():
    """Suggest the next sequential employee_id, e.g. EMP0031."""
    last = (
        Employee.objects
        .filter(employee_id__regex=r'^EMP\d+$')
        .order_by('-employee_id')
        .first()
    )
    if not last:
        return 'EMP0001'
    try:
        n = int(last.employee_id.replace('EMP', '')) + 1
    except ValueError:
        n = Employee.objects.count() + 1
    return f'EMP{n:04d}'


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def employee_create(request):
    """Create a new User + Employee in one form. HR Admin only."""

    if request.method == 'POST':
        form = EmployeeCreateForm(request.POST)
        if form.is_valid():
            employee = form.save()
            messages.success(
                request,
                _('Employee {name} ({eid}) created successfully.').format(
                    name=employee.user.full_name,
                    eid=employee.employee_id,
                ),
            )
            return redirect('employees:detail', employee_id=employee.employee_id)
    else:
        form = EmployeeCreateForm(initial={
            'employee_id': _next_employee_id(),
            'hire_date': timezone.now().date(),
            'status': Employee.Status.ACTIVE,
        })

    context = {
        'form': form,
    }
    return render(request, 'employees/form.html', context)


# ===========================================================================
# Edit employee
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def employee_edit(request, employee_id):
    """
    Edit an existing employee + their user account.
    HR Admin only. Pre-fills the form with current data.
    """
    employee = get_object_or_404(
        Employee.objects.select_related('user', 'department', 'position', 'manager__user'),
        employee_id=employee_id,
    )

    if request.method == 'POST':
        form = EmployeeEditForm(request.POST, employee=employee)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                _('Employee {name} updated successfully.').format(
                    name=employee.user.full_name,
                ),
            )
            return redirect('employees:detail', employee_id=employee.employee_id)
    else:
        # Pre-fill initial values from the existing record
        initial = {
            'email':           employee.user.email,
            'first_name':      employee.user.first_name,
            'last_name':       employee.user.last_name,
            'phone':           employee.user.phone,
            'role':            employee.user.role,
            'employee_id':     employee.employee_id,
            'department':      employee.department_id,
            'position':        employee.position_id,
            'manager':         employee.manager_id,
            'status':          employee.status,
            'hire_date':       employee.hire_date,
            'pinfl':           employee.pinfl or '',
            'passport_series': employee.passport_series,
            'passport_number': employee.passport_number,
            'stir':            employee.stir,
            'date_of_birth':   employee.date_of_birth,
            'gender':          employee.gender,
            'viloyat':         employee.viloyat,
            'tuman':           employee.tuman,
            'address':         employee.address,
            'emergency_name':  employee.emergency_name,
            'emergency_phone': employee.emergency_phone,
        }
        form = EmployeeEditForm(initial=initial, employee=employee)

    context = {
        'form': form,
        'employee': employee,
    }
    return render(request, 'employees/emp_edit.html', context)


# ===========================================================================
# Departments
# ===========================================================================

@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def department_list(request):
    """Grid of all active departments with stats."""
    q = request.GET.get('q', '').strip()

    qs = (
        Department.objects
        .filter(is_active=True)
        .select_related('head')
        .annotate(emp_count=Count('employees'))
        .order_by('name')
    )

    if q:
        qs = qs.filter(
            Q(name__icontains=q) |
            Q(code__icontains=q) |
            Q(description__icontains=q)
        )

    context = {
        'departments': qs,
        'total_count': qs.count(),
        'q': q,
    }
    return render(request, 'employees/dept_list.html', context)


@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def department_detail(request, code):
    """Show one department with its employees, positions, and stats."""
    department = get_object_or_404(
        Department.objects.select_related('head', 'parent'),
        code__iexact=code,
    )

    employees = (
        Employee.objects
        .filter(department=department)
        .select_related('user', 'position', 'manager__user')
        .order_by('user__first_name')
    )

    total_employees = employees.count()
    active_count = employees.filter(status=Employee.Status.ACTIVE).count()
    male_count = employees.filter(gender=Employee.Gender.MALE).count()
    female_count = employees.filter(gender=Employee.Gender.FEMALE).count()

    positions = (
        department.positions
        .filter(is_active=True)
        .annotate(emp_count=Count('employees'))
        .order_by('-emp_count', 'title')
    )

    status_labels = dict(Employee.Status.choices)
    by_status_qs = (
        employees
        .values('status')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    by_status = [
        {'label': status_labels.get(row['status'], row['status']),
         'code': row['status'],
         'count': row['count']}
        for row in by_status_qs
    ]

    context = {
        'department': department,
        'employees': employees,
        'positions': positions,
        'total_employees': total_employees,
        'active_count': active_count,
        'male_count': male_count,
        'female_count': female_count,
        'by_status': by_status,
    }
    return render(request, 'employees/dept_detail.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def department_create(request):
    """Create a new Department. HR Admin only."""

    if request.method == 'POST':
        form = DepartmentCreateForm(request.POST)
        if form.is_valid():
            department = form.save()
            messages.success(
                request,
                _('Department "{name}" ({code}) created successfully.').format(
                    name=department.name,
                    code=department.code,
                ),
            )
            return redirect('employees:dept_detail', code=department.code)
    else:
        form = DepartmentCreateForm()

    context = {
        'form': form,
    }
    return render(request, 'employees/dept_form.html', context)


# ===========================================================================
# Positions
# ===========================================================================

@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def position_list(request):
    """List of all positions, optionally filtered by department or search."""
    q = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()

    qs = (
        Position.objects
        .filter(is_active=True)
        .select_related('department')
        .annotate(emp_count=Count('employees'))
        .order_by('department__name', 'title')
    )

    if q:
        qs = qs.filter(
            Q(title__icontains=q) |
            Q(description__icontains=q) |
            Q(department__name__icontains=q)
        )
    if dept_id:
        qs = qs.filter(department_id=dept_id)

    # Group positions by department for the template
    grouped = {}
    for pos in qs:
        grouped.setdefault(pos.department, []).append(pos)

    departments = Department.objects.filter(is_active=True).order_by('name')

    context = {
        'positions': qs,
        'grouped': grouped,
        'total_count': qs.count(),
        'departments': departments,
        'q': q,
        'selected_dept': dept_id,
    }
    return render(request, 'employees/pos_list.html', context)


@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def position_detail(request, pk):
    """Show one position with its employees and salary info."""
    position = get_object_or_404(
        Position.objects.select_related('department'),
        pk=pk,
    )

    employees = (
        Employee.objects
        .filter(position=position)
        .select_related('user', 'department', 'manager__user')
        .order_by('user__first_name')
    )

    total_count = employees.count()
    active_count = employees.filter(status=Employee.Status.ACTIVE).count()

    context = {
        'position': position,
        'employees': employees,
        'total_count': total_count,
        'active_count': active_count,
    }
    return render(request, 'employees/pos_detail.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def position_create(request):
    """Create a new Position. HR Admin only."""

    if request.method == 'POST':
        form = PositionCreateForm(request.POST)
        if form.is_valid():
            position = form.save()
            messages.success(
                request,
                _('Position "{title}" created successfully.').format(title=position.title),
            )
            return redirect('employees:pos_detail', pk=position.pk)
    else:
        form = PositionCreateForm()

    context = {
        'form': form,
    }
    return render(request, 'employees/pos_form.html', context)