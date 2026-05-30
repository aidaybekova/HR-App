from django.contrib import admin
from .models import ReviewCycle, PerformanceReview, KPI, KPITemplate


@admin.register(ReviewCycle)
class ReviewCycleAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'status', 'review_count', 'completed_count')
    list_filter = ('status',)
    date_hierarchy = 'start_date'


class KPIInline(admin.TabularInline):
    model = KPI
    extra = 0


@admin.register(PerformanceReview)
class PerformanceReviewAdmin(admin.ModelAdmin):
    list_display = ('employee', 'cycle', 'status', 'overall_score', 'reviewed_by', 'completed_at')
    list_filter = ('status', 'cycle')
    search_fields = ('employee__user__first_name', 'employee__user__last_name', 'employee__employee_id')
    autocomplete_fields = ('employee', 'reviewed_by')
    inlines = [KPIInline]


@admin.register(KPI)
class KPIAdmin(admin.ModelAdmin):
    list_display = ('title', 'review', 'weight', 'score', 'is_ai_generated')
    list_filter = ('is_ai_generated',)


@admin.register(KPITemplate)
class KPITemplateAdmin(admin.ModelAdmin):
    list_display = ('title', 'suggested_weight', 'is_active')
    list_filter = ('is_active',)
    filter_horizontal = ('departments', 'positions')