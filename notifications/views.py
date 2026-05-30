from django.shortcuts import render

# Create your views here.
"""
Views for the notifications app.
"""

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Notification


@login_required
def notification_list(request):
    """
    Full list of the current user's notifications.
    Viewing this page marks unread notifications as read.
    """
    notifications = (
        Notification.objects
        .filter(recipient=request.user)
        .order_by('-created_at')
    )

    # Split into unread / read sections BEFORE we mark anything
    unread = [n for n in notifications if n.is_unread]
    read   = [n for n in notifications if not n.is_unread]

    # Mark all unread as read now
    if unread:
        Notification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).update(read_at=timezone.now())

    context = {
        'unread': unread,
        'read': read,
        'total_count': len(unread) + len(read),
    }
    return render(request, 'notifications/list.html', context)


@login_required
def open_notification(request, pk):
    """
    Mark a single notification as read and redirect to its link
    (or to the notification list if there's no link).
    Used when the user clicks a notification in the bell dropdown.
    """
    notification = get_object_or_404(
        Notification,
        pk=pk,
        recipient=request.user,
    )
    notification.mark_read()

    # Links are set internally, but guard against open redirects anyway:
    # only follow same-origin/relative targets.
    target = notification.link or '/'
    if not url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        target = '/'
    return HttpResponseRedirect(target)


@login_required
@require_POST
def mark_all_read(request):
    """Mark every unread notification for this user as read."""
    Notification.objects.filter(
        recipient=request.user,
        read_at__isnull=True,
    ).update(read_at=timezone.now())
    return redirect('notifications:list')