from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Department, Position, Employee


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'parent', 'head', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'code')
    autocomplete_fields = ('parent', 'head')


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ('title', 'department', 'base_salary', 'is_active')
    list_filter = ('department', 'is_active')
    search_fields = ('title',)
    autocomplete_fields = ('department',)


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('employee_id', 'full_name', 'department', 'position',
                    'manager', 'status', 'hire_date')
    list_filter = ('status', 'department', 'gender')
    search_fields = ('employee_id', 'user__email', 'user__first_name',
                     'user__last_name', 'pinfl')
    autocomplete_fields = ('user', 'manager', 'department', 'position')
    date_hierarchy = 'hire_date'
    fieldsets = (
        (None, {'fields': ('user', 'employee_id', 'status')}),
        (_('Personal'), {'fields': ('pinfl', 'passport_series', 'passport_number',
                                     'stir', 'date_of_birth', 'gender')}),
        (_('Address'), {'fields': ('viloyat', 'tuman', 'address')}),
        (_('Employment'), {'fields': ('department', 'position', 'manager',
                                       'hire_date', 'termination_date')}),
        (_('Emergency contact'), {'fields': ('emergency_name', 'emergency_phone')}),
    )