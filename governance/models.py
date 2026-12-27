from django.conf import settings
from django.db import models


class GovernanceRecord(models.Model):
    """General Assembly resolutions and committee meeting minutes."""

    class ResolutionType(models.TextChoices):
        GENERAL_ASSEMBLY_RESOLUTION = (
            'GENERAL_ASSEMBLY_RESOLUTION',
            'General Assembly Resolution',
        )
        COMMITTEE_MINUTE = 'COMMITTEE_MINUTE', 'Committee Minute'

    title = models.CharField(max_length=200)
    meeting_date = models.DateField()
    resolution_type = models.CharField(
        max_length=32,
        choices=ResolutionType.choices,
    )
    summary = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='governance_records',
    )

    class Meta:
        ordering = ['-meeting_date', '-pk']
        verbose_name = 'Governance Record'
        verbose_name_plural = 'Governance Records'

    def __str__(self):
        return f'{self.get_resolution_type_display()}: {self.title}'
