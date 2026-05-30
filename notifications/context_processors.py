"""
Context processors for the notifications app.

Inject 'unread_notifications_count' into every template context so the
top bar bell icon can show the number of unread notifications.
"""

from .models import Notification


def unread_notifications_count(request):
    """
    Returns a dict with:
        - unread_notifications_count: number of unread notifications for this user
        - recent_notifications: 5 most recent (for the dropdown preview)
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {
            'unread_notifications_count': 0,
            'recent_notifications': [],
        }

    qs = Notification.objects.filter(recipient=user)
    unread_count = qs.filter(read_at__isnull=True).count()
    recent = list(qs.order_by('-created_at')[:5])

    return {
        'unread_notifications_count': unread_count,
        'recent_notifications': recent,
    }