"""
Forms for the leave app.
"""

from datetime import date

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import LeaveType, LeaveRequest, LeaveBalance


class LeaveRequestForm(forms.Form):
    """Form for an employee to request leave."""

    leave_type = forms.ModelChoiceField(
        label=_('Leave type'),
        queryset=LeaveType.objects.filter(is_active=True).order_by('name'),
        empty_label=_('— Select leave type —'),
    )
    start_date = forms.DateField(
        label=_('Start date'),
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    end_date = forms.DateField(
        label=_('End date'),
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    reason = forms.CharField(
        label=_('Reason'),
        widget=forms.Textarea(attrs={
            'rows': 4,
            'placeholder': _('Briefly explain why you need this leave...'),
        }),
        help_text=_('Your manager will see this when reviewing the request.'),
    )

    def __init__(self, *args, employee=None, **kwargs):
        """Accept the employee so we can validate balance and overlaps."""
        self.employee = employee
        super().__init__(*args, **kwargs)

    # =======================================================================
    # Validation
    # =======================================================================

    def clean_start_date(self):
        start = self.cleaned_data['start_date']
        if start < date.today():
            raise ValidationError(_('Start date cannot be in the past.'))
        return start

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('start_date')
        end = cleaned.get('end_date')
        leave_type = cleaned.get('leave_type')

        # Skip cross-field checks if any required piece is missing
        if not (start and end and leave_type):
            return cleaned

        # 1. End date must not be before start date
        if end < start:
            self.add_error('end_date', _('End date cannot be earlier than start date.'))
            return cleaned

        # We need the employee to do balance / overlap checks
        if not self.employee:
            return cleaned

        # 2. Calculate requested weekdays
        from datetime import timedelta
        requested_days = 0
        current = start
        while current <= end:
            if current.weekday() < 5:
                requested_days += 1
            current += timedelta(days=1)

        if requested_days == 0:
            self.add_error(
                'start_date',
                _('The selected range contains no weekdays.'),
            )
            return cleaned

        # 3. Balance check (only if leave type has a fixed allowance)
        if leave_type.default_days_per_year > 0:
            balance = LeaveBalance.objects.filter(
                employee=self.employee,
                leave_type=leave_type,
                year=start.year,
            ).first()
            if balance:
                if requested_days > balance.remaining_days:
                    self.add_error(
                        'leave_type',
                        _('You only have %(remaining)s day(s) of %(name)s remaining; '
                          'you requested %(req)s.') % {
                              'remaining': balance.remaining_days,
                              'name': leave_type.name,
                              'req': requested_days,
                          },
                    )
                    return cleaned

        # 4. Overlap check — no other pending/approved request overlapping these dates
        overlapping = LeaveRequest.objects.filter(
            employee=self.employee,
            status__in=[LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED],
            start_date__lte=end,
            end_date__gte=start,
        ).exists()
        if overlapping:
            self.add_error(
                'start_date',
                _('You already have a pending or approved leave request '
                  'that overlaps with these dates.'),
            )

        return cleaned

    # =======================================================================
    # Save
    # =======================================================================

    def save(self):
        data = self.cleaned_data
        return LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=data['leave_type'],
            start_date=data['start_date'],
            end_date=data['end_date'],
            reason=data['reason'],
            status=LeaveRequest.Status.PENDING,
        )