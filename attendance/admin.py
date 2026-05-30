from django.contrib import admin
from .models import AttendanceRecord, WorkSchedule


@admin.register(WorkSchedule)
class WorkScheduleAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_time', 'end_time', 'lunch_minutes', 'late_grace_minutes', 'is_active')
    list_filter = ('is_active',)


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('employee', 'work_date', 'clock_in', 'clock_out', 'hours_worked', 'late_minutes', 'status')
    list_filter = ('status', 'work_date')
    search_fields = ('employee__employee_id', 'employee__user__first_name', 'employee__user__last_name')
    autocomplete_fields = ('employee',)
    date_hierarchy = 'work_date'
    readonly_fields = ('created_at', 'updated_at')