"""
Helper functions for creating notifications.

Other apps call create_notification(...) instead of constructing
Notification objects manually. This keeps the calling code clean and
makes it easy to add cross-cutting behavior later (e.g. send email,
push notification, etc).
"""

from .models import Notification


def create_notification(recipient, title, message='', kind=Notification.Kind.INFO, link=''):
    """
    Create a notification for one user.

    Args:
        recipient: a User instance (the person who'll see the notification)
        title:     short headline (e.g. "Leave request approved")
        message:   optional longer body
        kind:      Notification.Kind value (drives color/icon)
        link:      optional URL to jump to when clicked

    Returns:
        The created Notification instance, or None if recipient is invalid.
    """
    if recipient is None or not getattr(recipient, 'is_authenticated', True):
        # Safety check: don't try to notify a None or anonymous user.
        # (For a User loaded from DB, is_authenticated is True by default.)
        return None

    return Notification.objects.create(
        recipient=recipient,
        title=title,
        message=message,
        kind=kind,
        link=link,
    )


def create_notifications_bulk(recipients, title, message='', kind=Notification.Kind.INFO, link=''):
    """
    Create the same notification for many users in one query.

    Useful for e.g. notifying all HR Admins at once.

    Args:
        recipients: iterable of User instances
        title:      same as create_notification
        message:    same as create_notification
        kind:       same as create_notification
        link:       same as create_notification

    Returns:
        list of created Notification instances
    """
    notifications = [
        Notification(
            recipient=user,
            title=title,
            message=message,
            kind=kind,
            link=link,
        )
        for user in recipients if user is not None
    ]
    if notifications:
        Notification.objects.bulk_create(notifications)
    return notifications