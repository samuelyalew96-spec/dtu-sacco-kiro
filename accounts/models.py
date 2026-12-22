from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    MANAGER        = 'MANAGER',        'Manager'
    ACCOUNTANT     = 'ACCOUNTANT',     'Accountant'
    CASHIER        = 'CASHIER',        'Cashier'
    LOAN_COMMITTEE = 'LOAN_COMMITTEE', 'Loan Committee'
    MEMBER         = 'MEMBER',         'Member'


class UserManager(BaseUserManager):
    def create_user(self, username, email, password, role, **extra_fields):
        """Create and return a regular User with hashed password."""
        if not username:
            raise ValueError('Username is required.')
        if not email:
            raise ValueError('Email is required.')
        if role not in Role.values:
            raise ValueError(f'Role must be one of {Role.values}.')
        email = self.normalize_email(email)
        user = self.model(username=username, email=email, role=role, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, email, password, **extra_fields):
        """Create and return a superuser with MANAGER role."""
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(username, email, password, role=Role.MANAGER, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Custom user model for DTU SACCO.
    Exactly five roles; passwords are always hashed via set_password().
    """
    username    = models.CharField(max_length=150, unique=True)
    email       = models.EmailField(max_length=254, unique=True)
    role        = models.CharField(max_length=20, choices=Role.choices)
    is_active   = models.BooleanField(default=True)
    is_staff    = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD  = 'username'
    REQUIRED_FIELDS = ['email', 'role']

    class Meta:
        verbose_name = 'User'
        ordering     = ['username']

    def __str__(self):
        return f'{self.username} ({self.role})'


# ---------------------------------------------------------------------------
# Signal handlers — AuditLog integration (Requirement 2.7)
# ---------------------------------------------------------------------------

from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver


@receiver(pre_save, sender=User)
def _store_previous_role(sender, instance, **kwargs):
    """Cache the current DB role on the instance so post_save can diff it."""
    if instance.pk:
        try:
            instance._previous_role = sender.objects.get(pk=instance.pk).role
        except sender.DoesNotExist:
            instance._previous_role = None
    else:
        instance._previous_role = None


@receiver(post_save, sender=User)
def _audit_user_save(sender, instance, created, **kwargs):
    """Write an AuditLog entry on User creation or role change."""
    # Lazy import to avoid circular dependency with core
    from core.services import audit_write

    if created:
        audit_write(
            user=instance,
            action='USER_CREATED',
            model_name='User',
            object_id=str(instance.pk),
            old_value=None,
            new_value={'username': instance.username, 'role': instance.role},
        )
    else:
        previous_role = getattr(instance, '_previous_role', None)
        if previous_role is not None and previous_role != instance.role:
            audit_write(
                user=instance,
                action='ROLE_CHANGED',
                model_name='User',
                object_id=str(instance.pk),
                old_value={'role': previous_role},
                new_value={'role': instance.role},
            )
