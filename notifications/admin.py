from django.contrib import admin
from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'kind', 'title', 'created_at', 'read_at')
    list_filter = ('kind', 'read_at')
    search_fields = ('recipient__email', 'title', 'message')
    autocomplete_fields = ('recipient',)
    date_hierarchy = 'created_at'
    readonly_fields = ('created_at',)