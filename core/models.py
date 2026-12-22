from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """
    Append-only event ledger.
    Records every significant action: member registration/approval,
    SystemConfiguration changes, financial postings, and loan decisions.
    No record may ever be updated or deleted after creation.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='audit_entries',
    )
    timestamp  = models.DateTimeField(auto_now_add=True)
    action     = models.CharField(max_length=100)
    model_name = models.CharField(max_length=100)
    object_id  = models.CharField(max_length=100)
    old_value  = models.JSONField(null=True, blank=True)
    new_value  = models.JSONField(null=True, blank=True)
    ip_address = models.CharField(max_length=45, null=True, blank=True)

    class Meta:
        ordering   = ['-timestamp']
        verbose_name = 'Audit Log'
        indexes = [
            models.Index(fields=['model_name', 'object_id']),
            models.Index(fields=['user', 'timestamp']),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError(
                'AuditLog records are immutable. '
                'Updates to existing records are forbidden.'
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            'AuditLog records are immutable. '
            'Deletion is forbidden.'
        )

    def __str__(self):
        return f'[{self.timestamp}] {self.action} on {self.model_name} #{self.object_id}'


class SystemConfiguration(models.Model):
    """
    Key-value store for configurable financial parameters.

    Only the Manager role may create, update, or delete records.
    All callers must read values via core.services.get_config() — never
    hard-code the values or access this model directly in business logic.

    Seed records (task 10.3):
        loan_interest_rate              = '10.00'
        voluntary_savings_interest_rate = '7.00'
        loan_ceiling                    = '300000.00'
        dividend_distribution_enabled   = 'True'
    """
    key         = models.CharField(max_length=100, unique=True)
    value       = models.CharField(max_length=500)
    description = models.TextField(blank=True, default='')
    updated_by  = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='config_updates',
    )
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering     = ['key']
        verbose_name = 'System Configuration'

    def clean(self):
        """Validate configurable bounds for known keys."""
        from decimal import Decimal, InvalidOperation
        from django.core.exceptions import ValidationError

        numeric_keys = {
            'loan_ceiling': (Decimal('0.01'), Decimal('999999999.99')),
            'voluntary_savings_interest_rate': (Decimal('0'), Decimal('100')),
            'loan_interest_rate': (Decimal('0'), Decimal('100')),
        }
        if self.key in numeric_keys:
            lo, hi = numeric_keys[self.key]
            try:
                v = Decimal(self.value)
            except InvalidOperation:
                raise ValidationError(
                    {self.key: f'Value for "{self.key}" must be a valid decimal number.'}
                )
            if not (lo <= v <= hi):
                raise ValidationError(
                    {self.key: f'Value for "{self.key}" must be between {lo} and {hi}.'}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.key} = {self.value}'


from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=SystemConfiguration)
def _audit_config_save(sender, instance, created, **kwargs):
    """Write an AuditLog entry whenever a SystemConfiguration record is saved."""
    from core.services import audit_write
    action = 'CONFIG_CREATED' if created else 'CONFIG_UPDATED'
    audit_write(
        user=instance.updated_by,
        action=action,
        model_name='SystemConfiguration',
        object_id=str(instance.pk),
        old_value=None,   # captured before save in service layer for updates
        new_value={'key': instance.key, 'value': instance.value},
    )


class Member(models.Model):
    """
    Cooperative membership record for a permanent DTU employee.
    One Member per User (OneToOne).
    Encodes eligibility data used by savings and loan services.
    """

    class Gender(models.TextChoices):
        MALE   = 'MALE',   'Male'
        FEMALE = 'FEMALE', 'Female'

    class MaritalStatus(models.TextChoices):
        SINGLE   = 'SINGLE',   'Single'
        MARRIED  = 'MARRIED',  'Married'
        DIVORCED = 'DIVORCED', 'Divorced'
        WIDOWED  = 'WIDOWED',  'Widowed'

    class Status(models.TextChoices):
        ACTIVE   = 'ACTIVE',   'Active'
        INACTIVE = 'INACTIVE', 'Inactive'
        EXITED   = 'EXITED',   'Exited'

    user                    = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='member_profile',
    )
    employee_id             = models.CharField(max_length=30, unique=True)
    full_name               = models.CharField(max_length=200)
    national_id             = models.CharField(max_length=50, unique=True)
    gender                  = models.CharField(max_length=10, choices=Gender.choices)
    marital_status          = models.CharField(max_length=15, choices=MaritalStatus.choices)
    phone_number            = models.CharField(max_length=20)
    department              = models.CharField(max_length=100)
    job_title               = models.CharField(max_length=100)
    gross_salary            = models.DecimalField(max_digits=15, decimal_places=2)
    date_joined_cooperative = models.DateField()
    date_left               = models.DateField(null=True, blank=True)
    status                  = models.CharField(
        max_length=10, choices=Status.choices, default=Status.INACTIVE
    )
    is_permanent_employee   = models.BooleanField(default=False)

    class Meta:
        ordering     = ['date_joined_cooperative']
        verbose_name = 'Member'
        constraints  = [
            models.UniqueConstraint(
                fields=['user'],
                condition=models.Q(status='ACTIVE'),
                name='unique_active_member_per_user',
            )
        ]

    # ------------------------------------------------------------------
    # months_active — computed property (BR8 gate)
    # ------------------------------------------------------------------

    @property
    def months_active(self) -> int:
        """
        Returns the number of complete calendar months between
        date_joined_cooperative and today (or date_left if set).
        Result is always >= 0 (invariant).
        """
        from datetime import date
        end = self.date_left if self.date_left else date.today()
        if end < self.date_joined_cooperative:
            return 0
        years  = end.year  - self.date_joined_cooperative.year
        months = end.month - self.date_joined_cooperative.month
        total  = years * 12 + months
        # Subtract 1 if the end day hasn't yet reached the start day this month
        if end.day < self.date_joined_cooperative.day:
            total -= 1
        return max(0, total)

    # ------------------------------------------------------------------
    # BR1 enforcement via clean()
    # ------------------------------------------------------------------

    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.is_permanent_employee and self.status == self.Status.ACTIVE:
            raise ValidationError(
                'BR1: Only permanent DTU employees may be activated as members.'
            )
        if (
            self.date_left is not None
            and self.date_left < self.date_joined_cooperative
        ):
            raise ValidationError(
                'date_left must be on or after date_joined_cooperative.'
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.full_name} ({self.employee_id})'


@receiver(post_save, sender=Member)
def _audit_member_save(sender, instance, created, **kwargs):
    """Write an AuditLog entry on Member creation or status change."""
    from core.services import audit_write
    if created:
        audit_write(
            user=instance.user,
            action='MEMBER_CREATED',
            model_name='Member',
            object_id=str(instance.pk),
            old_value=None,
            new_value={'employee_id': instance.employee_id, 'status': instance.status},
        )
    else:
        # Status-change diff is detected by comparing to previously stored value.
        # Services that change status must set instance._previous_status before saving.
        previous_status = getattr(instance, '_previous_status', None)
        if previous_status is not None and previous_status != instance.status:
            audit_write(
                user=instance.user,
                action='MEMBER_STATUS_CHANGED',
                model_name='Member',
                object_id=str(instance.pk),
                old_value={'status': previous_status},
                new_value={'status': instance.status},
            )
