from django.contrib import admin
from .models import SalaryProfile, PayrollPeriod, Payslip, PayslipItem


@admin.register(SalaryProfile)
class SalaryProfileAdmin(admin.ModelAdmin):
    list_display = ('employee', 'pay_type', 'monthly_salary', 'hourly_rate', 'effective_date')
    list_filter = ('pay_type',)
    search_fields = ('employee__user__first_name', 'employee__user__last_name', 'employee__employee_id')
    autocomplete_fields = ('employee',)


@admin.register(PayrollPeriod)
class PayrollPeriodAdmin(admin.ModelAdmin):
    list_display = ('name', 'month', 'status', 'payslip_count', 'total_gross', 'total_net')
    list_filter = ('status',)
    date_hierarchy = 'month'


class PayslipItemInline(admin.TabularInline):
    model = PayslipItem
    extra = 0


@admin.register(Payslip)
class PayslipAdmin(admin.ModelAdmin):
    list_display = ('employee', 'period', 'gross_pay', 'total_deductions', 'net_pay')
    list_filter = ('period', 'pay_type')
    search_fields = ('employee__user__first_name', 'employee__user__last_name')
    inlines = [PayslipItemInline]


@admin.register(PayslipItem)
class PayslipItemAdmin(admin.ModelAdmin):
    list_display = ('payslip', 'kind', 'label', 'amount')
    list_filter = ('kind',)