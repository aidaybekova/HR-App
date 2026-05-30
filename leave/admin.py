from django.contrib import admin

from .models import LeaveType, LeaveBalance, LeaveRequest


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'default_days_per_year', 'is_paid', 'requires_approval', 'is_active')
    list_filter = ('is_paid', 'is_active', 'requires_approval')
    search_fields = ('name', 'code')
    ordering = ('name',)


@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'year', 'total_days', 'used_days')
    list_filter = ('year', 'leave_type')
    search_fields = ('employee__user__first_name', 'employee__user__last_name', 'employee__employee_id')
    autocomplete_fields = ('employee',)


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'start_date', 'end_date', 'total_days', 'status', 'approver')
    list_filter = ('status', 'leave_type', 'start_date')
    search_fields = ('employee__user__first_name', 'employee__user__last_name', 'employee__employee_id', 'reason')
    autocomplete_fields = ('employee', 'approver')
    readonly_fields = ('total_days', 'created_at', 'updated_at', 'decided_at')
    date_hierarchy = 'start_date'