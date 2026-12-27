"""
core/services.py
----------------
Shared service functions for the core app.

get_config()   – reads a SystemConfiguration value from the DB (always fresh).
audit_write()  – inserts an append-only AuditLog record.
"""
from __future__ import annotations

from typing import Any, Callable


def get_config(key: str, cast: Callable = str) -> Any:
    """
    Read a SystemConfiguration value by key and return it cast to `cast`.

    Args:
        key:  The SystemConfiguration.key to look up.
        cast: A callable to convert the stored string value (e.g. Decimal, bool).
              Defaults to str (no conversion).

    Returns:
        The value after applying `cast`.

    Raises:
        SystemConfiguration.DoesNotExist: if no record with the given key exists.
    """
    # Import inside function to avoid circular imports at module load time.
    from core.models import SystemConfiguration
    obj = SystemConfiguration.objects.get(key=key)
    return cast(obj.value)


def audit_write(
    user,
    action: str,
    model_name: str,
    object_id: str,
    old_value,
    new_value,
    ip_address: str | None = None,
) -> None:
    """
    Insert a new AuditLog record.

    This function must never be called on an existing AuditLog record.
    It is safe to call from post_save signal handlers.

    Args:
        user:        The User who performed the action (may be None for system events).
        action:      Short action label, e.g. 'USER_CREATED', 'ROLE_CHANGED'.
        model_name:  Name of the affected model, e.g. 'User', 'Member'.
        object_id:   String PK of the affected object.
        old_value:   Dict or None — previous state snapshot (stored as JSON).
        new_value:   Dict or None — new state snapshot (stored as JSON).
        ip_address:  IPv4 or IPv6 address of the requesting client, or None.
    """
    from core.models import AuditLog
    AuditLog.objects.create(
        user=user,
        action=action,
        model_name=model_name,
        object_id=str(object_id),
        old_value=old_value,
        new_value=new_value,
        ip_address=ip_address,
    )


# ---------------------------------------------------------------------------
# Manager portal services (member approval + system configuration)
# ---------------------------------------------------------------------------

def approve_member_registration(member, user, ip_address=None):
    """
    Activate a pending member registration (Manager action).

    BR1 is enforced by Member.clean()/save(): activation is rejected with a
    ValidationError when is_permanent_employee is False.

    Returns the refreshed Member instance.
    """
    from django.core.exceptions import ValidationError

    from core.models import AuditLog, Member

    if member.status == Member.Status.ACTIVE:
        raise ValidationError('This member is already active.')

    old_status = member.status
    member.status = Member.Status.ACTIVE
    try:
        # Member.save() runs full_clean(), which enforces BR1.
        member.save()
    except ValidationError:
        # Restore in-memory state before surfacing the rejection.
        member.status = old_status
        raise

    # The post_save signal records MEMBER_STATUS_CHANGED; this entry captures
    # the Manager decision explicitly (Requirement 3.7 / 5.3).
    audit_write(
        user=user,
        action='MEMBER_REGISTRATION_APPROVED',
        model_name='Member',
        object_id=str(member.pk),
        old_value={'status': old_status},
        new_value={'status': Member.Status.ACTIVE, 'employee_id': member.employee_id},
        ip_address=ip_address,
    )
    member.refresh_from_db()
    return member


def reject_member_registration(member, user, reason='', ip_address=None):
    """
    Reject a pending member registration (Manager action) with a reason.

    Sets the member's status to EXITED and records the decision in the audit
    log. Returns the refreshed Member instance.
    """
    from django.core.exceptions import ValidationError

    from core.models import Member

    if member.status == Member.Status.ACTIVE:
        raise ValidationError('An active member cannot be rejected; exit them instead.')

    old_status = member.status
    member.status = Member.Status.EXITED
    member.save()

    audit_write(
        user=user,
        action='MEMBER_REGISTRATION_REJECTED',
        model_name='Member',
        object_id=str(member.pk),
        old_value={'status': old_status},
        new_value={'status': Member.Status.EXITED, 'reason': reason},
        ip_address=ip_address,
    )
    member.refresh_from_db()
    return member


def update_system_configuration(key, value, user, ip_address=None):
    """
    Update one SystemConfiguration value (Manager-only action).

    The model's clean() validates numeric bounds (loan_ceiling > 0, interest
    rates within [0, 100]); invalid values raise ValidationError and leave the
    stored record unchanged. Every accepted change is audited by the model's
    post_save signal; this function adds a decision entry naming the actor.
    """
    from django.core.exceptions import ValidationError

    from core.models import SystemConfiguration

    try:
        cfg = SystemConfiguration.objects.get(key=key)
    except SystemConfiguration.DoesNotExist:
        raise ValidationError(f'Unknown configuration key: {key}')

    old_value = cfg.value
    cfg.value = value
    cfg.updated_by = user
    try:
        # SystemConfiguration.save() runs full_clean() (bounds validation).
        cfg.save()
    except ValidationError:
        cfg.refresh_from_db()
        raise

    audit_write(
        user=user,
        action='SYSTEM_CONFIGURATION_APPLIED',
        model_name='SystemConfiguration',
        object_id=str(cfg.pk),
        old_value={'key': key, 'value': old_value},
        new_value={'key': key, 'value': value},
        ip_address=ip_address,
    )
    return cfg


def process_member_exit(member, reason, user):
    """Settle loan obligations from savings/guarantor before exiting a member."""
    from django.core.exceptions import ValidationError
    from django.db import transaction
    from django.utils import timezone

    from core.models import Member
    from loans.models import LoanApplication

    reason = (reason or '').strip()
    if not reason:
        raise ValidationError('An exit reason is required.')
    if member.status == Member.Status.EXITED:
        raise ValidationError('This member has already exited.')

    pending_application_statuses = (
        LoanApplication.Status.QUEUED,
        LoanApplication.Status.POSTPONED,
        LoanApplication.Status.COMMITTEE_APPROVED,
        LoanApplication.Status.APPROVED,
    )
    active_borrowed = LoanApplication.objects.filter(
        member=member, status__in=pending_application_statuses
    ).exists()
    if active_borrowed:
        raise ValidationError(
            'Member exit clearance is blocked: an un-disbursed loan application '
            'must be decided first.'
        )
    from loans.services import ACTIVE_STATUSES, payoff_figure, recover_default_from_guarantor

    active_guarantees = LoanApplication.objects.filter(
        guarantor=member, status__in=ACTIVE_STATUSES
    ).exists()
    if active_guarantees:
        raise ValidationError(
            'Member exit clearance is blocked: the member is guaranteeing an active loan.'
        )

    with transaction.atomic():
        from loans.models import RepaymentSchedule
        from savings.services import deduct_savings_balances

        loans = LoanApplication.objects.select_for_update().filter(
            member=member, status=LoanApplication.Status.DISBURSED,
        ).order_by('queue_sequence')
        for loan in loans:
            outstanding = payoff_figure(loan)
            remaining = deduct_savings_balances(
                member,
                outstanding,
                user,
                f'Member exit loan settlement for loan #{loan.queue_sequence}',
            )
            if remaining > 0:
                recover_default_from_guarantor(
                    loan, user, outstanding_amount=remaining,
                )
            else:
                today = timezone.localdate()
                RepaymentSchedule.objects.filter(loan=loan, paid=False).update(
                    paid=True, paid_date=today,
                )
                old_loan_status = loan.status
                loan.status = LoanApplication.Status.SETTLED
                loan.save(update_fields=['status'])
                audit_write(
                    user=user,
                    action='LOAN_EXIT_SETTLED',
                    model_name='LoanApplication',
                    object_id=str(loan.pk),
                    old_value={'status': old_loan_status},
                    new_value={
                        'status': LoanApplication.Status.SETTLED,
                        'principal_paid': str(outstanding),
                        'reason': 'member_exit',
                    },
                )

        old_status = member.status
        member.status = Member.Status.EXITED
        member.date_left = timezone.localdate()
        member.save(update_fields=['status', 'date_left'])
        audit_write(
            user=user,
            action='MEMBER_EXIT_CLEARANCE',
            model_name='Member',
            object_id=str(member.pk),
            old_value={'status': old_status, 'date_left': None},
            new_value={
                'status': Member.Status.EXITED,
                'date_left': member.date_left.isoformat(),
                'reason': reason,
            },
        )
    return member
