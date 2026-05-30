"""
Payroll models.

SalaryProfile  — each employee's pay setup (fixed monthly OR hourly)
PayrollPeriod  — a monthly payroll run (e.g. "May 2026")
Payslip        — one per employee per period (gross, deductions, net)
PayslipItem    — line items on a payslip (earnings + deductions)
"""

from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from employees.models import Employee

User = get_user_model()


def _money(value):
    """Round a Decimal to 2 places, half-up."""
    return Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


# ===========================================================================
# Salary Profile
# ===========================================================================

class SalaryProfile(models.Model):
    """
    Each employee's pay setup. One active profile per employee.
    """

    class PayType(models.TextChoices):
        FIXED  = 'FIXED',  _('Fixed monthly salary')
        HOURLY = 'HOURLY', _('Hourly rate')

    employee = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        related_name='salary_profile',
        verbose_name=_('Employee'),
    )

    pay_type = models.CharField(
        max_length=8,
        choices=PayType.choices,
        default=PayType.FIXED,
        verbose_name=_('Pay type'),
    )

    # For FIXED: monthly salary. For HOURLY: leave 0.
    monthly_salary = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Monthly salary'),
        help_text=_('Used when pay type is Fixed.'),
    )

    # For HOURLY: rate per hour. For FIXED: leave 0.
    hourly_rate = models.DecimalField(
        max_digits=12, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Hourly rate'),
        help_text=_('Used when pay type is Hourly.'),
    )

    effective_date = models.DateField(
        default=timezone.now,
        verbose_name=_('Effective from'),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Salary Profile')
        verbose_name_plural = _('Salary Profiles')

    def __str__(self):
        return f'{self.employee.user.full_name} — {self.get_pay_type_display()}'

    @property
    def is_hourly(self):
        return self.pay_type == self.PayType.HOURLY

    @property
    def base_rate_display(self):
        if self.is_hourly:
            return f'{self.hourly_rate}/hr'
        return f'{self.monthly_salary}/mo'


# ===========================================================================
# Payroll Period
# ===========================================================================

class PayrollPeriod(models.Model):
    """
    A monthly payroll run. HR creates one per month, then processes it.
    """

    class Status(models.TextChoices):
        DRAFT     = 'DRAFT',     _('Draft')
        PROCESSED = 'PROCESSED', _('Processed')
        PAID      = 'PAID',      _('Paid')

    name = models.CharField(
        max_length=60,
        verbose_name=_('Name'),
        help_text=_('e.g. May 2026'),
    )
    # First day of the month this period covers
    month = models.DateField(
        verbose_name=_('Month'),
        help_text=_('Use the first day of the month, e.g. 2026-05-01'),
    )

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name=_('Status'),
    )

    notes = models.TextField(blank=True, verbose_name=_('Notes'))

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='created_payroll_periods',
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-month']
        verbose_name = _('Payroll Period')
        verbose_name_plural = _('Payroll Periods')

    def __str__(self):
        return self.name

    @property
    def payslip_count(self):
        return self.payslips.count()

    @property
    def total_gross(self):
        return self.payslips.aggregate(s=models.Sum('gross_pay'))['s'] or Decimal('0')

    @property
    def total_net(self):
        return self.payslips.aggregate(s=models.Sum('net_pay'))['s'] or Decimal('0')

    @property
    def total_tax(self):
        return self.payslips.aggregate(s=models.Sum('total_deductions'))['s'] or Decimal('0')


# ===========================================================================
# Payslip
# ===========================================================================

class Payslip(models.Model):
    """
    One payslip per employee per period.
    """

    period = models.ForeignKey(
        PayrollPeriod,
        on_delete=models.CASCADE,
        related_name='payslips',
        verbose_name=_('Period'),
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='payslips',
        verbose_name=_('Employee'),
    )

    # Snapshot of how pay was computed (so later salary changes don't rewrite history)
    pay_type = models.CharField(max_length=8, default='FIXED')
    hours_worked = models.DecimalField(
        max_digits=8, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Hours worked'),
    )
    base_rate = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Base rate'),
        help_text=_('Monthly salary or hourly rate at time of processing.'),
    )

    gross_pay = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Gross pay'),
    )
    total_deductions = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Total deductions'),
    )
    net_pay = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Net pay'),
    )

    currency = models.CharField(max_length=8, default='UZS')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-period__month', 'employee__user__first_name']
        constraints = [
            models.UniqueConstraint(
                fields=['period', 'employee'],
                name='unique_employee_per_period',
            )
        ]
        verbose_name = _('Payslip')
        verbose_name_plural = _('Payslips')

    def __str__(self):
        return f'{self.employee.user.full_name} — {self.period.name}'


# ===========================================================================
# Payslip Item (line items)
# ===========================================================================

class PayslipItem(models.Model):
    """
    A line item on a payslip — either an earning or a deduction.
    """

    class Kind(models.TextChoices):
        EARNING   = 'EARNING',   _('Earning')
        DEDUCTION = 'DEDUCTION', _('Deduction')

    payslip = models.ForeignKey(
        Payslip,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name=_('Payslip'),
    )
    kind = models.CharField(
        max_length=10,
        choices=Kind.choices,
        verbose_name=_('Kind'),
    )
    label = models.CharField(max_length=100, verbose_name=_('Label'))
    amount = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Amount'),
    )
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['kind', 'order', 'id']
        verbose_name = _('Payslip Item')
        verbose_name_plural = _('Payslip Items')

    def __str__(self):
        return f'{self.get_kind_display()}: {self.label} ({self.amount})'