"""
Payroll views.

HR Admin:
- salary_list / salary_edit: manage each employee's salary profile
- period_list / period_create / period_detail: payroll periods
- process_period: generate payslips for everyone
- mark_paid: mark a period as paid
- payslip_detail: view a single payslip

Personal:
- my_payslips: employee's own payslip history

Exports:
- payslip_pdf / period_pdf: PDF payslip and payroll-register downloads
- period_xlsx: Excel summary of a period
"""

from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from employees.models import Employee
from notifications.models import Notification
from notifications.utils import create_notification
from .models import SalaryProfile, PayrollPeriod, Payslip, PayslipItem, _money


def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin


# ===========================================================================
# Salary Profiles
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def salary_list(request):
    """List all employees with their salary profiles."""
    employees = (
        Employee.objects
        .filter(status=Employee.Status.ACTIVE)
        .select_related('user', 'department', 'position', 'salary_profile')
        .order_by('user__first_name')
    )
    context = {
        'employees': employees,
        'currency': settings.PAYROLL_CURRENCY,
    }
    return render(request, 'payroll/salary_list.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def salary_edit(request, employee_id):
    """Set or update an employee's salary profile."""
    employee = get_object_or_404(Employee, pk=employee_id)
    profile = SalaryProfile.objects.filter(employee=employee).first()

    if request.method == 'POST':
        pay_type = request.POST.get('pay_type', SalaryProfile.PayType.FIXED)
        monthly_str = request.POST.get('monthly_salary', '0').strip() or '0'
        hourly_str = request.POST.get('hourly_rate', '0').strip() or '0'

        try:
            monthly = _money(monthly_str)
        except Exception:
            monthly = Decimal('0')
        try:
            hourly = _money(hourly_str)
        except Exception:
            hourly = Decimal('0')

        if profile:
            profile.pay_type = pay_type
            profile.monthly_salary = monthly
            profile.hourly_rate = hourly
            profile.save()
        else:
            profile = SalaryProfile.objects.create(
                employee=employee,
                pay_type=pay_type,
                monthly_salary=monthly,
                hourly_rate=hourly,
            )

        messages.success(request, _('Salary profile saved for %(name)s.') % {'name': employee.user.full_name})
        return redirect('payroll:salary_list')

    context = {
        'employee': employee,
        'profile': profile,
        'currency': settings.PAYROLL_CURRENCY,
    }
    return render(request, 'payroll/salary_edit.html', context)


# ===========================================================================
# Payroll Periods
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def period_list(request):
    """List all payroll periods."""
    periods = PayrollPeriod.objects.all().order_by('-month')
    context = {
        'periods': periods,
        'currency': settings.PAYROLL_CURRENCY,
    }
    return render(request, 'payroll/period_list.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def period_create(request):
    """Create a new payroll period."""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        month_str = request.POST.get('month', '').strip()
        notes = request.POST.get('notes', '').strip()

        if not all([name, month_str]):
            messages.error(request, _('Please fill in the name and month.'))
            return render(request, 'payroll/period_create.html')

        # Validate the month and normalise it to the first day of the month.
        try:
            month_date = datetime.strptime(month_str, '%Y-%m-%d').date().replace(day=1)
        except ValueError:
            messages.error(request, _('Enter a valid month date (YYYY-MM-DD).'))
            return render(request, 'payroll/period_create.html')

        period = PayrollPeriod.objects.create(
            name=name,
            month=month_date,
            notes=notes,
            status=PayrollPeriod.Status.DRAFT,
            created_by=request.user,
        )
        messages.success(request, _('Payroll period "%(name)s" created. Click "Process" to generate payslips.') % {'name': name})
        return redirect('payroll:period_detail', pk=period.pk)

    return render(request, 'payroll/period_create.html')


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def period_detail(request, pk):
    """Show a payroll period with all its payslips."""
    period = get_object_or_404(PayrollPeriod, pk=pk)
    payslips = (
        Payslip.objects
        .filter(period=period)
        .select_related('employee__user', 'employee__department')
        .order_by('employee__user__first_name')
    )
    context = {
        'period': period,
        'payslips': payslips,
        'currency': settings.PAYROLL_CURRENCY,
    }
    return render(request, 'payroll/period_detail.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
@require_POST
def process_period(request, pk):
    """
    Generate a payslip for every active employee with a salary profile.
    Fixed staff: gross = monthly salary.
    Hourly staff: gross = hourly rate × hours worked (from Attendance).
    Income tax = configured % of gross. Net = gross − tax.
    Idempotent — clears existing payslips and regenerates.
    """
    period = get_object_or_404(PayrollPeriod, pk=pk)
    tax_rate = Decimal(str(settings.PAYROLL_INCOME_TAX_RATE)) / Decimal('100')
    currency = settings.PAYROLL_CURRENCY

    # Pull hours worked from Attendance for hourly employees
    from attendance.models import AttendanceRecord
    from calendar import monthrange

    year = period.month.year
    month = period.month.month
    last_day = monthrange(year, month)[1]
    month_start = period.month.replace(day=1)
    month_end = period.month.replace(day=last_day)

    profiles = (
        SalaryProfile.objects
        .filter(employee__status=Employee.Status.ACTIVE)
        .select_related('employee__user')
    )

    created = 0
    with transaction.atomic():
        # Clear existing payslips for a clean re-run
        Payslip.objects.filter(period=period).delete()

        for profile in profiles:
            emp = profile.employee

            if profile.is_hourly:
                # Sum hours worked from attendance in this month
                hours = (
                    AttendanceRecord.objects
                    .filter(employee=emp, work_date__gte=month_start, work_date__lte=month_end)
                    .aggregate(s=Sum('hours_worked'))['s'] or Decimal('0')
                )
                hours = _money(hours)
                base_rate = profile.hourly_rate
                gross = _money(base_rate * hours)
            else:
                hours = Decimal('0')
                base_rate = profile.monthly_salary
                gross = _money(base_rate)

            tax = _money(gross * tax_rate)
            net = _money(gross - tax)

            payslip = Payslip.objects.create(
                period=period,
                employee=emp,
                pay_type=profile.pay_type,
                hours_worked=hours,
                base_rate=base_rate,
                gross_pay=gross,
                total_deductions=tax,
                net_pay=net,
                currency=currency,
            )

            # Line items
            if profile.is_hourly:
                PayslipItem.objects.create(
                    payslip=payslip, kind=PayslipItem.Kind.EARNING,
                    label=_('Hourly pay (%(h)s hrs × %(r)s)') % {'h': hours, 'r': base_rate},
                    amount=gross, order=0,
                )
            else:
                PayslipItem.objects.create(
                    payslip=payslip, kind=PayslipItem.Kind.EARNING,
                    label=_('Monthly salary'), amount=gross, order=0,
                )
            PayslipItem.objects.create(
                payslip=payslip, kind=PayslipItem.Kind.DEDUCTION,
                label=_('Income tax (%(p)s%%)') % {'p': settings.PAYROLL_INCOME_TAX_RATE},
                amount=tax, order=0,
            )
            created += 1

        period.status = PayrollPeriod.Status.PROCESSED
        period.processed_at = timezone.now()
        period.save(update_fields=['status', 'processed_at', 'updated_at'])

    messages.success(request, _('Processed %(n)d payslips.') % {'n': created})
    return redirect('payroll:period_detail', pk=period.pk)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
@require_POST
def mark_paid(request, pk):
    """Mark a period as paid and notify all employees."""
    period = get_object_or_404(PayrollPeriod, pk=pk)
    period.status = PayrollPeriod.Status.PAID
    period.save(update_fields=['status', 'updated_at'])

    # Notify each employee
    for payslip in period.payslips.select_related('employee__user'):
        create_notification(
            recipient=payslip.employee.user,
            title=_('Your %(period)s payslip is ready') % {'period': period.name},
            message=_('Net pay: %(net)s %(cur)s') % {'net': payslip.net_pay, 'cur': payslip.currency},
            kind=Notification.Kind.SUCCESS,
            link=reverse('payroll:payslip_detail', kwargs={'pk': payslip.pk}),
        )

    messages.success(request, _('Period marked as paid and employees notified.'))
    return redirect('payroll:period_detail', pk=period.pk)


# ===========================================================================
# Payslip detail
# ===========================================================================

@login_required
def payslip_detail(request, pk):
    """View a single payslip. Visible to the employee, their manager, or HR."""
    payslip = get_object_or_404(
        Payslip.objects.select_related('employee__user', 'employee__department', 'employee__position', 'period'),
        pk=pk,
    )
    user = request.user
    is_self = (payslip.employee.user_id == user.id)
    is_manager = payslip.employee.manager and payslip.employee.manager.user_id == user.id

    if not (is_self or is_manager or user.is_hr_admin):
        messages.error(request, _("You don't have permission to view this payslip."))
        return redirect('payroll:my_payslips')

    earnings = payslip.items.filter(kind=PayslipItem.Kind.EARNING)
    deductions = payslip.items.filter(kind=PayslipItem.Kind.DEDUCTION)

    context = {
        'payslip': payslip,
        'earnings': earnings,
        'deductions': deductions,
        'is_self': is_self,
    }
    return render(request, 'payroll/payslip_detail.html', context)


# ===========================================================================
# Personal — My Payslips
# ===========================================================================

@login_required
def my_payslips(request):
    """The current user's own payslip history."""
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        messages.error(request, _('Your account is not linked to an Employee profile. Please contact HR.'))
        return redirect('employees:home')

    payslips = (
        Payslip.objects
        .filter(employee=employee, period__status=PayrollPeriod.Status.PAID)
        .select_related('period')
        .order_by('-period__month')
    )
    context = {
        'employee': employee,
        'payslips': payslips,
    }
    return render(request, 'payroll/my_payslips.html', context)


# ===========================================================================
# PDF Export
# ===========================================================================

@login_required
def payslip_pdf(request, pk):
    """Download a payslip as a PDF. Visible to the employee, their manager, or HR."""
    from django.http import HttpResponse
    from .pdf import build_payslip_pdf

    payslip = get_object_or_404(
        Payslip.objects.select_related('employee__user', 'employee__department', 'employee__position', 'period'),
        pk=pk,
    )
    user = request.user
    is_self = (payslip.employee.user_id == user.id)
    is_manager = payslip.employee.manager and payslip.employee.manager.user_id == user.id

    if not (is_self or is_manager or user.is_hr_admin):
        messages.error(request, _("You don't have permission to download this payslip."))
        return redirect('payroll:my_payslips')

    pdf_bytes = build_payslip_pdf(payslip)

    safe_name = payslip.employee.user.full_name.replace(' ', '_')
    safe_period = payslip.period.name.replace(' ', '_')
    filename = f'payslip_{safe_name}_{safe_period}.pdf'

    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def period_pdf(request, pk):
    """Download all payslips in a period as one combined PDF."""
    from django.http import HttpResponse
    from .pdf import build_period_pdf

    period = get_object_or_404(PayrollPeriod, pk=pk)
    payslips = (
        Payslip.objects
        .filter(period=period)
        .select_related('employee__user', 'employee__department', 'employee__position', 'period')
        .order_by('employee__user__first_name')
    )
    if not payslips:
        messages.warning(request, _('No payslips to export. Process the period first.'))
        return redirect('payroll:period_detail', pk=pk)

    pdf_bytes = build_period_pdf(period, payslips)
    safe_period = period.name.replace(' ', '_')
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="payslips_{safe_period}.pdf"'
    return response


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def period_xlsx(request, pk):
    """Download an Excel summary of all payslips in a period."""
    from django.http import HttpResponse
    from .excel import build_period_xlsx

    period = get_object_or_404(PayrollPeriod, pk=pk)
    payslips = (
        Payslip.objects
        .filter(period=period)
        .select_related('employee__user', 'employee__department')
        .order_by('employee__user__first_name')
    )
    if not payslips:
        messages.warning(request, _('No payslips to export. Process the period first.'))
        return redirect('payroll:period_detail', pk=pk)

    xlsx_bytes = build_period_xlsx(period, payslips)
    safe_period = period.name.replace(' ', '_')
    response = HttpResponse(
        xlsx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="payroll_{safe_period}.xlsx"'
    return response