"""
Notification model.

A Notification is a tiny message sent to a User about something
that happened in the app — e.g. "Your leave request was approved".

Each notification:
- Belongs to a recipient User
- Has a kind (color-coded category)
- Has a title and a message
- Optionally links to another page (e.g. the leave request detail)
- Has a read_at timestamp (NULL = unread)
"""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):

    class Kind(models.TextChoices):
        # Generic kinds — used for color/icon
        INFO     = 'INFO',     _('Info')
        SUCCESS  = 'SUCCESS',  _('Success')
        WARNING  = 'WARNING',  _('Warning')
        ERROR    = 'ERROR',    _('Error')

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
        verbose_name=_('Recipient'),
    )
    kind = models.CharField(
        max_length=10,
        choices=Kind.choices,
        default=Kind.INFO,
        verbose_name=_('Kind'),
    )
    title = models.CharField(
        max_length=200,
        verbose_name=_('Title'),
    )
    message = models.TextField(
        blank=True,
        verbose_name=_('Message'),
    )
    link = models.CharField(
        max_length=500,
        blank=True,
        verbose_name=_('Link'),
        help_text=_('Optional URL to navigate to when clicked'),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(
        null=True, blank=True,
        verbose_name=_('Read at'),
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['recipient', '-created_at']),
            models.Index(fields=['recipient', 'read_at']),
        ]
        verbose_name = _('Notification')
        verbose_name_plural = _('Notifications')

    def __str__(self):
        return f'{self.recipient} · {self.title}'

    @property
    def is_unread(self):
        return self.read_at is None

    def mark_read(self):
        """Mark this notification as read (no-op if already read)."""
        if self.read_at is None:
            self.read_at = timezone.now()
            self.save(update_fields=['read_at'])