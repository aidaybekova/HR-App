"""
Performance review models.

ReviewCycle    — a review period (e.g. Q1 2026, Annual 2026)
PerformanceReview — one per employee per cycle
KPI            — individual KPI within a review (with weight, target, score)
KPITemplate    — library of pre-made KPIs HR can re-use
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from employees.models import Employee, Department, Position

User = get_user_model()


# ===========================================================================
# Review Cycle
# ===========================================================================

class ReviewCycle(models.Model):
    """
    A review period that applies to multiple employees.
    HR creates a cycle, then PerformanceReview objects are spawned for each
    employee inside that cycle.
    """

    class Status(models.TextChoices):
        DRAFT      = 'DRAFT',      _('Draft')
        ACTIVE     = 'ACTIVE',     _('Active')
        COMPLETED  = 'COMPLETED',  _('Completed')
        ARCHIVED   = 'ARCHIVED',   _('Archived')

    name = models.CharField(
        max_length=120,
        verbose_name=_('Name'),
        help_text=_('e.g. Q1 2026, Annual Review 2026'),
    )
    start_date = models.DateField(verbose_name=_('Period start'))
    end_date = models.DateField(verbose_name=_('Period end'))

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name=_('Status'),
    )
    description = models.TextField(
        blank=True,
        verbose_name=_('Description'),
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='created_cycles',
        verbose_name=_('Created by'),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_date']
        verbose_name = _('Review Cycle')
        verbose_name_plural = _('Review Cycles')

    def __str__(self):
        return self.name

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    @property
    def review_count(self):
        return self.reviews.count()

    @property
    def completed_count(self):
        return self.reviews.filter(status=PerformanceReview.Status.COMPLETED).count()


# ===========================================================================
# Performance Review
# ===========================================================================

class PerformanceReview(models.Model):
    """
    One review per employee per cycle.
    Workflow: DRAFT → SELF_REVIEW → MANAGER_REVIEW → COMPLETED
    """

    class Status(models.TextChoices):
        DRAFT          = 'DRAFT',          _('Draft')
        SELF_REVIEW    = 'SELF_REVIEW',    _('Self-review in progress')
        MANAGER_REVIEW = 'MANAGER_REVIEW', _('Manager review in progress')
        COMPLETED      = 'COMPLETED',      _('Completed')

    cycle = models.ForeignKey(
        ReviewCycle,
        on_delete=models.CASCADE,
        related_name='reviews',
        verbose_name=_('Review cycle'),
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='performance_reviews',
        verbose_name=_('Employee'),
    )

    status = models.CharField(
        max_length=18,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name=_('Status'),
    )

    # Free-text feedback (manager's narrative — AI scores from this)
    manager_feedback = models.TextField(
        blank=True,
        verbose_name=_('Manager feedback'),
        help_text=_('Manager\'s free-text feedback about the employee\'s performance.'),
    )
    self_feedback = models.TextField(
        blank=True,
        verbose_name=_('Self feedback'),
        help_text=_('Employee\'s self-assessment.'),
    )

    # AI-generated summary
    ai_summary = models.TextField(
        blank=True,
        verbose_name=_('AI summary'),
    )

    # Overall score (weighted average of KPI scores)
    overall_score = models.DecimalField(
        max_digits=4, decimal_places=2,
        default=Decimal('0'),
        verbose_name=_('Overall score (0-10)'),
    )

    # Manager who completed the review
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='completed_reviews',
        verbose_name=_('Reviewed by'),
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-cycle__start_date', 'employee__user__first_name']
        constraints = [
            models.UniqueConstraint(
                fields=['cycle', 'employee'],
                name='unique_employee_per_cycle',
            )
        ]
        indexes = [
            models.Index(fields=['employee', '-created_at']),
            models.Index(fields=['cycle', 'status']),
        ]
        verbose_name = _('Performance Review')
        verbose_name_plural = _('Performance Reviews')

    def __str__(self):
        return f'{self.employee.user.full_name} · {self.cycle.name}'

    @property
    def is_completed(self):
        return self.status == self.Status.COMPLETED

    def compute_overall_score(self):
        """
        Compute weighted average of KPI scores. Returns 0 if no KPIs or
        no weights set.
        """
        # Count every KPI that has actually been scored — including a
        # deliberate 0 ("serious concerns"). Only unscored (NULL) KPIs are
        # left out of the weighted average.
        kpis = self.kpis.filter(score__isnull=False)
        if not kpis.exists():
            return Decimal('0')

        total_weight = sum(k.weight for k in kpis)
        if total_weight == 0:
            return Decimal('0')

        weighted = sum(k.score * k.weight for k in kpis)
        return round(weighted / total_weight, 2)


# ===========================================================================
# KPI (individual KPI inside a Review)
# ===========================================================================

class KPI(models.Model):
    """
    A single KPI line item within a PerformanceReview.
    """

    review = models.ForeignKey(
        PerformanceReview,
        on_delete=models.CASCADE,
        related_name='kpis',
        verbose_name=_('Review'),
    )

    title = models.CharField(
        max_length=200,
        verbose_name=_('KPI'),
        help_text=_('e.g. "Sprint velocity", "Customer satisfaction"'),
    )
    description = models.TextField(
        blank=True,
        verbose_name=_('Description'),
        help_text=_('What this KPI measures and how.'),
    )

    weight = models.PositiveIntegerField(
        default=10,
        verbose_name=_('Weight (%)'),
        help_text=_('Relative importance, in percent. Should total ~100 across all KPIs.'),
    )

    target = models.CharField(
        max_length=100,
        blank=True,
        verbose_name=_('Target'),
        help_text=_('e.g. "Complete 90% of sprint commitments"'),
    )
    actual = models.CharField(
        max_length=100,
        blank=True,
        verbose_name=_('Actual'),
        help_text=_('What the employee actually delivered.'),
    )

    # Score 0-10. NULL = not yet scored (distinct from a deliberate 0).
    score = models.DecimalField(
        max_digits=4, decimal_places=2,
        null=True, blank=True, default=None,
        verbose_name=_('Score (0-10)'),
    )

    # Was this KPI generated by AI?
    is_ai_generated = models.BooleanField(
        default=False,
        verbose_name=_('AI generated'),
    )

    notes = models.TextField(
        blank=True,
        verbose_name=_('Notes'),
    )

    order = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = _('KPI')
        verbose_name_plural = _('KPIs')

    def __str__(self):
        return f'{self.title} ({self.weight}%)'


# ===========================================================================
# KPI Template (re-usable library)
# ===========================================================================

class KPITemplate(models.Model):
    """
    Re-usable KPI templates HR can pick from when building reviews.
    Tagged by department/position for easier filtering.
    """

    title = models.CharField(max_length=200, verbose_name=_('Title'))
    description = models.TextField(blank=True, verbose_name=_('Description'))

    suggested_weight = models.PositiveIntegerField(
        default=10,
        verbose_name=_('Suggested weight (%)'),
    )
    target_template = models.CharField(
        max_length=200,
        blank=True,
        verbose_name=_('Target template'),
        help_text=_('Example target text. Can include placeholders.'),
    )

    # Optional tags for filtering
    departments = models.ManyToManyField(
        Department,
        blank=True,
        related_name='kpi_templates',
        verbose_name=_('Applicable departments'),
    )
    positions = models.ManyToManyField(
        Position,
        blank=True,
        related_name='kpi_templates',
        verbose_name=_('Applicable positions'),
    )

    is_active = models.BooleanField(default=True, verbose_name=_('Active'))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['title']
        verbose_name = _('KPI Template')
        verbose_name_plural = _('KPI Templates')

    def __str__(self):
        return self.title