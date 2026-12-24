from django.db import models


class NotificationLog(models.Model):
    class Status(models.TextChoices):
        SENT = 'SENT', 'Sent'
        FAILED = 'FAILED', 'Failed'

    recipient_member = models.ForeignKey(
        'core.Member',
        on_delete=models.CASCADE,
        related_name='notification_logs',
    )
    phone_number = models.CharField(max_length=20)
    message = models.TextField()
    event_type = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
