"""
Performance review views.

HR Admin:
- cycle_list: list all review cycles
- cycle_create: create a new review cycle
- cycle_detail: see all reviews in a cycle
- spawn_reviews: bulk-create reviews for all active employees in a cycle

Personal:
- my_reviews: my own reviews across all cycles
- team_reviews: reviews I (as manager) need to complete

Detail / actions:
- review_detail: the main review form
- kpi_add, kpi_delete: KPI CRUD
- start_manager_review: transition status
- complete_review: finalize the review

AI hooks (will work once API is configured):
- ai_suggest_kpis, ai_score, ai_summary
"""

from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q, Count
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from employees.models import Employee
from notifications.models import Notification
from notifications.utils import create_notification
from .models import ReviewCycle, PerformanceReview, KPI


def _is_hr_admin(user):
    return user.is_authenticated and user.is_hr_admin


def _is_manager_or_hr(user):
    return user.is_authenticated and (user.is_hr_admin or user.is_manager)


# ===========================================================================
# HR Admin — Cycle management
# ===========================================================================

@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def cycle_list(request):
    """List all review cycles with progress."""
    cycles = ReviewCycle.objects.annotate(
        n_reviews=Count('reviews'),
        n_completed=Count('reviews', filter=Q(reviews__status=PerformanceReview.Status.COMPLETED)),
    ).order_by('-start_date')

    context = {
        'cycles': cycles,
        'total_count': cycles.count(),
    }
    return render(request, 'performance/cycle_list.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def cycle_create(request):
    """Create a new review cycle."""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        start_date_str = request.POST.get('start_date', '').strip()
        end_date_str = request.POST.get('end_date', '').strip()
        description = request.POST.get('description', '').strip()

        # Basic validation
        if not all([name, start_date_str, end_date_str]):
            messages.error(request, _('Please fill in all required fields.'))
            return render(request, 'performance/cycle_create.html')

        try:
            cycle = ReviewCycle.objects.create(
                name=name,
                start_date=start_date_str,
                end_date=end_date_str,
                description=description,
                status=ReviewCycle.Status.DRAFT,
                created_by=request.user,
            )
            messages.success(
                request,
                _('Review cycle "%(name)s" created. Click "Spawn reviews" to assign it to employees.') % {'name': name},
            )
            return redirect('performance:cycle_detail', pk=cycle.pk)
        except Exception as e:
            messages.error(request, _('Could not create cycle: %(err)s') % {'err': str(e)})

    return render(request, 'performance/cycle_create.html')


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
def cycle_detail(request, pk):
    """Show a single cycle with all its reviews + progress."""
    cycle = get_object_or_404(ReviewCycle, pk=pk)
    reviews = (
        PerformanceReview.objects
        .select_related('employee__user', 'employee__department', 'employee__position', 'reviewed_by')
        .filter(cycle=cycle)
        .order_by('employee__user__first_name')
    )

    # Stats
    total = reviews.count()
    completed = reviews.filter(status=PerformanceReview.Status.COMPLETED).count()
    in_progress = reviews.filter(
        status__in=[PerformanceReview.Status.SELF_REVIEW, PerformanceReview.Status.MANAGER_REVIEW]
    ).count()
    draft = reviews.filter(status=PerformanceReview.Status.DRAFT).count()
    completion_pct = round((completed / total) * 100, 1) if total else 0

    context = {
        'cycle': cycle,
        'reviews': reviews,
        'total': total,
        'completed': completed,
        'in_progress': in_progress,
        'draft': draft,
        'completion_pct': completion_pct,
    }
    return render(request, 'performance/cycle_detail.html', context)


@login_required
@user_passes_test(_is_hr_admin, login_url='/en/')
@require_POST
def spawn_reviews(request, pk):
    """
    Bulk-create PerformanceReview for every active employee in this cycle.
    Idempotent — won't duplicate existing reviews.
    """
    cycle = get_object_or_404(ReviewCycle, pk=pk)

    active_employees = Employee.objects.filter(status=Employee.Status.ACTIVE)
    existing_ids = set(
        PerformanceReview.objects.filter(cycle=cycle).values_list('employee_id', flat=True)
    )

    created = 0
    skipped = 0
    with transaction.atomic():
        for emp in active_employees:
            if emp.id in existing_ids:
                skipped += 1
                continue
            PerformanceReview.objects.create(
                cycle=cycle,
                employee=emp,
                status=PerformanceReview.Status.DRAFT,
            )
            created += 1

        # Activate the cycle if it was a draft
        if cycle.status == ReviewCycle.Status.DRAFT and created > 0:
            cycle.status = ReviewCycle.Status.ACTIVE
            cycle.save(update_fields=['status', 'updated_at'])

    messages.success(
        request,
        _('Created %(created)d reviews (%(skipped)d already existed).') % {
            'created': created, 'skipped': skipped,
        },
    )
    return redirect('performance:cycle_detail', pk=cycle.pk)


# ===========================================================================
# Personal — My Reviews
# ===========================================================================

@login_required
def my_reviews(request):
    """List the current user's own performance reviews."""
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        messages.error(
            request,
            _('Your account is not linked to an Employee profile. Please contact HR.'),
        )
        return redirect('employees:home')

    reviews = (
        PerformanceReview.objects
        .select_related('cycle', 'reviewed_by')
        .filter(employee=employee)
        .order_by('-cycle__start_date')
    )

    context = {
        'employee': employee,
        'reviews': reviews,
        'total_count': reviews.count(),
    }
    return render(request, 'performance/my_reviews.html', context)


# ===========================================================================
# Manager — Team Reviews
# ===========================================================================

@login_required
@user_passes_test(_is_manager_or_hr, login_url='/en/')
def team_reviews(request):
    """
    Reviews the current user (as manager) needs to work on.
    HR sees all; managers see their direct reports.
    """
    user = request.user

    qs = (
        PerformanceReview.objects
        .select_related('employee__user', 'employee__department', 'cycle')
    )

    if user.is_hr_admin:
        reviews = qs.exclude(status=PerformanceReview.Status.COMPLETED)
    else:
        my_employee = Employee.objects.filter(user=user).first()
        if my_employee:
            reviews = qs.filter(
                employee__manager=my_employee
            ).exclude(status=PerformanceReview.Status.COMPLETED)
        else:
            reviews = qs.none()

    reviews = reviews.order_by('-cycle__start_date', 'employee__user__first_name')

    context = {
        'reviews': reviews,
        'total_count': reviews.count(),
    }
    return render(request, 'performance/team_reviews.html', context)


# ===========================================================================
# Review Detail (the main form)
# ===========================================================================

@login_required
def review_detail(request, pk):
    """
    Main review page — KPIs, feedback, scores, AI buttons.
    Visible to: the employee themselves, their manager, or HR Admins.
    """
    review = get_object_or_404(
        PerformanceReview.objects.select_related(
            'employee__user',
            'employee__department',
            'employee__position',
            'employee__manager__user',
            'cycle',
            'reviewed_by',
        ),
        pk=pk,
    )

    user = request.user
    is_self = (review.employee.user_id == user.id)
    is_manager = (
        review.employee.manager
        and review.employee.manager.user_id == user.id
    )

    if not (is_self or is_manager or user.is_hr_admin):
        messages.error(request, _("You don't have permission to view this review."))
        return redirect('performance:my_reviews')

    # Handle saving feedback from the form
    if request.method == 'POST':
        action = request.POST.get('action', '')

        if action == 'save_self_feedback' and is_self:
            review.self_feedback = request.POST.get('self_feedback', '').strip()
            if review.status == PerformanceReview.Status.DRAFT:
                review.status = PerformanceReview.Status.SELF_REVIEW
            review.save(update_fields=['self_feedback', 'status', 'updated_at'])
            messages.success(request, _('Self-review saved.'))

        elif action == 'save_manager_feedback' and (is_manager or user.is_hr_admin):
            review.manager_feedback = request.POST.get('manager_feedback', '').strip()
            review.save(update_fields=['manager_feedback', 'updated_at'])
            messages.success(request, _('Feedback saved.'))

        elif action == 'save_scores' and (is_manager or user.is_hr_admin):
            for kpi in review.kpis.all():
                score_str = request.POST.get(f'score_{kpi.id}', '').strip()
                notes = request.POST.get(f'notes_{kpi.id}', '').strip()
                # Blank means "not scored" (NULL); a typed 0 is a real score.
                if score_str:
                    try:
                        kpi.score = max(Decimal('0'), min(Decimal('10'), Decimal(score_str)))
                    except (ValueError, ArithmeticError):
                        kpi.score = None
                else:
                    kpi.score = None
                kpi.notes = notes
                kpi.save(update_fields=['score', 'notes', 'updated_at'])
            # Recompute overall
            review.overall_score = review.compute_overall_score()
            review.save(update_fields=['overall_score', 'updated_at'])
            messages.success(request, _('Scores saved.'))

        return redirect('performance:review_detail', pk=review.pk)

    kpis = review.kpis.all()
    total_weight = sum(k.weight for k in kpis)

    context = {
        'review': review,
        'kpis': kpis,
        'total_weight': total_weight,
        'is_self': is_self,
        'is_manager': is_manager,
        'can_edit_kpis': (is_manager or user.is_hr_admin) and not review.is_completed,
        'can_score': (is_manager or user.is_hr_admin) and not review.is_completed,
    }
    return render(request, 'performance/review_detail.html', context)


# ===========================================================================
# KPI Add / Delete
# ===========================================================================

@login_required
@require_POST
def kpi_add(request, pk):
    """Add a KPI to a review (manager/HR only)."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id

    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    if review.is_completed:
        messages.error(request, _("This review is already completed."))
        return redirect('performance:review_detail', pk=pk)

    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    target = request.POST.get('target', '').strip()
    try:
        weight = int(request.POST.get('weight', '10'))
    except ValueError:
        weight = 10

    if not title:
        messages.error(request, _("KPI title is required."))
        return redirect('performance:review_detail', pk=pk)

    KPI.objects.create(
        review=review,
        title=title,
        description=description,
        target=target,
        weight=max(1, min(100, weight)),
    )
    messages.success(request, _('KPI added.'))
    return redirect('performance:review_detail', pk=pk)


@login_required
@require_POST
def kpi_delete(request, pk, kpi_id):
    """Delete a KPI from a review (manager/HR only)."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id

    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    if review.is_completed:
        messages.error(request, _("This review is already completed."))
        return redirect('performance:review_detail', pk=pk)

    KPI.objects.filter(pk=kpi_id, review=review).delete()
    messages.success(request, _('KPI removed.'))
    return redirect('performance:review_detail', pk=pk)


# ===========================================================================
# Status transitions
# ===========================================================================

@login_required
@require_POST
def start_manager_review(request, pk):
    """Move from SELF_REVIEW to MANAGER_REVIEW."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id

    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    review.status = PerformanceReview.Status.MANAGER_REVIEW
    review.save(update_fields=['status', 'updated_at'])
    messages.success(request, _('Manager review started.'))
    return redirect('performance:review_detail', pk=pk)


@login_required
@require_POST
def complete_review(request, pk):
    """Finalize the review."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id

    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    review.status = PerformanceReview.Status.COMPLETED
    review.reviewed_by = user
    review.completed_at = timezone.now()
    review.overall_score = review.compute_overall_score()
    review.save()

    # Notify the employee
    create_notification(
        recipient=review.employee.user,
        title=_('Your %(cycle)s review is complete') % {'cycle': review.cycle.name},
        message=_('Overall score: %(score)s/10') % {'score': review.overall_score},
        kind=Notification.Kind.SUCCESS,
        link=reverse('performance:review_detail', kwargs={'pk': review.pk}),
    )

    messages.success(request, _('Review completed and employee notified.'))
    return redirect('performance:review_detail', pk=pk)


# ===========================================================================
# AI hooks (won't work until API is configured — graceful failure)
# ===========================================================================

@login_required
@require_POST
def ai_suggest_kpis(request, pk):
    """Generate KPI suggestions via AI."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id
    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    try:
        from .ai import suggest_kpis as ai_suggest
        suggested = ai_suggest(review.employee)
        if not suggested:
            messages.warning(request, _('AI returned no suggestions. Try again.'))
            return redirect('performance:review_detail', pk=pk)

        for s in suggested:
            KPI.objects.create(
                review=review,
                title=s['title'],
                description=s['description'],
                weight=s['weight'],
                target=s['target'],
                is_ai_generated=True,
            )
        messages.success(
            request,
            _('Added %(n)d AI-suggested KPIs. Review them and adjust weights as needed.') % {'n': len(suggested)},
        )
    except RuntimeError as e:
        messages.error(request, _('AI not configured: %(err)s') % {'err': str(e)})
    except Exception as e:
        messages.error(request, _('AI call failed: %(err)s') % {'err': str(e)})

    return redirect('performance:review_detail', pk=pk)


@login_required
@require_POST
def ai_score(request, pk):
    """Score the review's KPIs using the manager's narrative feedback."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id
    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    if not review.manager_feedback or not review.manager_feedback.strip():
        messages.warning(request, _('Add manager feedback first, then click "Score with AI".'))
        return redirect('performance:review_detail', pk=pk)

    try:
        from .ai import score_review as ai_score_fn
        scores = ai_score_fn(review)
        if not scores:
            messages.warning(request, _('AI could not score the review. Try adding more detail to the feedback.'))
            return redirect('performance:review_detail', pk=pk)

        for kpi in review.kpis.all():
            if kpi.id in scores:
                kpi.score = Decimal(str(scores[kpi.id]['score']))
                kpi.notes = scores[kpi.id]['justification']
                kpi.save(update_fields=['score', 'notes', 'updated_at'])

        review.overall_score = review.compute_overall_score()
        review.save(update_fields=['overall_score', 'updated_at'])
        messages.success(request, _('AI scored all KPIs. Review and adjust as needed.'))
    except RuntimeError as e:
        messages.error(request, _('AI not configured: %(err)s') % {'err': str(e)})
    except Exception as e:
        messages.error(request, _('AI call failed: %(err)s') % {'err': str(e)})

    return redirect('performance:review_detail', pk=pk)


@login_required
@require_POST
def ai_summary(request, pk):
    """Generate the final AI summary."""
    review = get_object_or_404(PerformanceReview, pk=pk)
    user = request.user
    is_manager = review.employee.manager and review.employee.manager.user_id == user.id
    if not (is_manager or user.is_hr_admin):
        messages.error(request, _("Permission denied."))
        return redirect('performance:review_detail', pk=pk)

    try:
        from .ai import generate_summary
        summary = generate_summary(review)
        if summary:
            review.ai_summary = summary
            review.save(update_fields=['ai_summary', 'updated_at'])
            messages.success(request, _('AI summary generated.'))
        else:
            messages.warning(request, _('AI returned no summary.'))
    except RuntimeError as e:
        messages.error(request, _('AI not configured: %(err)s') % {'err': str(e)})
    except Exception as e:
        messages.error(request, _('AI call failed: %(err)s') % {'err': str(e)})

    return redirect('performance:review_detail', pk=pk)