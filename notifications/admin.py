from django.contrib import admin
from .models import NotificationLog


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'recipient_member', 'event_type', 'status', 'phone_number')
    list_filter = ('event_type', 'status')
    search_fields = ('recipient_member__employee_id', 'phone_number', 'message')
    readonly_fields = (
        'recipient_member', 'phone_number', 'message', 'event_type', 'status', 'created_at',
    )
