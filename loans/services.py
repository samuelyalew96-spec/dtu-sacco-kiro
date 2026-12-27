"""
loans/services.py
-----------------
Business-rule service functions for the loans app.

Phase 1 functions (BR3/BR4/BR5/BR8) are retained; this module adds the full
application lifecycle: submission, FCFS queue decisions (BR10), postponement
(BR12), CBE cheque disbursement (BR7), amortization schedules, and the
principal-only early settlement figure (BR11).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.constants import (
    LOAN_AMOUNT_MULTIPLIER,
    LOAN_MIN_MEMBERSHIP_MONTHS,
    LOAN_TENOR_MAX_MONTHS,
    LOAN_TENOR_MIN_MONTHS,
)
from core.services import audit_write, get_config

TWO_PLACES = Decimal('0.01')


def _q(value: Decimal) -> Decimal:
    """Quantize to 2 decimal places, ROUND_HALF_UP."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _parse_amount(raw) -> Decimal:
    try:
        amount = Decimal(str(raw).strip())
    except (InvalidOperation, AttributeError, TypeError):
        raise ValidationError('Amount must be a valid decimal number.')
    if amount <= 0:
        raise ValidationError('Amount must be greater than zero.')
    return amount


# ---------------------------------------------------------------------------
# Phase 1 rule functions (BR3, BR4, BR5, BR8)
# ---------------------------------------------------------------------------

def _get_voluntary_savings_balance(member) -> Decimal:
    """Current voluntary savings balance from the savings ledger."""
    from savings.models import SavingsAccount

    account = SavingsAccount.objects.filter(member=member).first()
    return account.voluntary_balance if account else Decimal('0.00')


def _get_share_capital_balance(member) -> Decimal:
    """Current share capital balance from the savings ledger."""
    from savings.models import SavingsAccount

    account = SavingsAccount.objects.filter(member=member).first()
    return account.share_capital_balance if account else Decimal('0.00')


def calculate_max_loan_amount(member) -> Decimal:
    """
    BR3 + BR4: min(6 × (voluntary savings + share capital), configured ceiling).
    Raises ValueError when the member is not ACTIVE.
    """
    from core.models import Member

    if member.status != Member.Status.ACTIVE:
        raise ValueError(
            f'calculate_max_loan_amount requires an ACTIVE member; '
            f'got status={member.status!r}.'
        )

    formula_result = LOAN_AMOUNT_MULTIPLIER * (
        _get_voluntary_savings_balance(member) + _get_share_capital_balance(member)
    )
    loan_ceiling = get_config('loan_ceiling', cast=Decimal)
    return min(_q(formula_result), loan_ceiling)


def validate_loan_tenor(months: int) -> None:
    """BR5: tenor must be 12–60 monthly installments inclusive."""
    if months is None or not (LOAN_TENOR_MIN_MONTHS <= months <= LOAN_TENOR_MAX_MONTHS):
        raise ValidationError(
            f'Loan tenor must be between {LOAN_TENOR_MIN_MONTHS} and '
            f'{LOAN_TENOR_MAX_MONTHS} months inclusive (BR5).'
        )


def validate_loan_eligibility(member) -> None:
    """BR8: at least 6 months of active membership before applying."""
    if member.months_active < LOAN_MIN_MEMBERSHIP_MONTHS:
        raise ValidationError(
            f'BR8: A member must have at least {LOAN_MIN_MEMBERSHIP_MONTHS} months '
            f'of active membership before applying for a loan. '
            f'This member has {member.months_active} month(s).'
        )


# ---------------------------------------------------------------------------
# Guarantor validation (BR9)
# ---------------------------------------------------------------------------

ACTIVE_STATUSES = (
    'QUEUED', 'POSTPONED', 'COMMITTEE_APPROVED', 'APPROVED', 'DISBURSED',
)


def validate_guarantor(guarantor, applicant) -> None:
    """
    BR9: the guarantor must be an ACTIVE member who is not already
    guaranteeing another active loan, and cannot be the applicant.
    """
    from core.models import Member
    from loans.models import LoanApplication

    if guarantor is None:
        raise ValidationError('A guarantor is required for every loan application.')
    if guarantor.pk == applicant.pk:
        raise ValidationError('A member cannot guarantee their own loan.')
    if guarantor.status != Member.Status.ACTIVE:
        raise ValidationError(
            f'Guarantor {guarantor.employee_id} is not an ACTIVE member (BR9).'
        )
    already = LoanApplication.objects.filter(
        guarantor=guarantor,
        status__in=ACTIVE_STATUSES,
    ).exists()
    if already:
        raise ValidationError(
            f'Guarantor {guarantor.employee_id} is already guaranteeing another '
            f'active loan (BR9).'
        )


# ---------------------------------------------------------------------------
# Application lifecycle
# ---------------------------------------------------------------------------

def queue_head():
    """The first QUEUED application in strict FCFS order (BR10), or None."""
    from loans.models import LoanApplication

    return (
        LoanApplication.objects.filter(status=LoanApplication.Status.QUEUED)
        .order_by('queue_sequence')
        .first()
    )


def submit_application(member, requested_amount, tenor_months, guarantor, spousal_consent):
    """
    Create a QUEUED LoanApplication after enforcing every gate:
    BR6 (no active loan/application + spousal consent when married),
    BR8 (membership months), BR3/BR4 (amount ≤ max eligible), BR5 (tenor),
    BR9 (guarantor eligibility). Returns the created application.
    """
    from core.models import Member
    from loans.models import LoanApplication

    if member.status != Member.Status.ACTIVE:
        raise ValidationError('Only ACTIVE members may apply for loans.')
    if LoanApplication.objects.filter(member=member, status__in=ACTIVE_STATUSES).exists():
        raise ValidationError(
            'You already have an active loan or pending application (BR6).'
        )

    validate_loan_eligibility(member)            # BR8
    amount = _parse_amount(requested_amount)
    max_amount = calculate_max_loan_amount(member)  # BR3 + BR4
    if amount > max_amount:
        raise ValidationError(
            f'Requested amount {amount} ETB exceeds your maximum eligible amount '
            f'of {max_amount} ETB (BR3/BR4).'
        )
    validate_loan_tenor(int(tenor_months))       # BR5
    validate_guarantor(guarantor, member)         # BR9

    if member.marital_status == Member.MaritalStatus.MARRIED and not spousal_consent:
        raise ValidationError(
            'Spousal consent is required for married applicants (BR6).'
        )

    last = LoanApplication.objects.order_by('-queue_sequence').first()
    next_sequence = (last.queue_sequence + 1) if last else 1

    application = LoanApplication.objects.create(
        member=member,
        requested_amount=amount,
        tenor_months=int(tenor_months),
        guarantor=guarantor,
        spousal_consent=bool(spousal_consent),
        status=LoanApplication.Status.QUEUED,
        queue_sequence=next_sequence,
    )
    audit_write(
        user=member.user, action='LOAN_APPLICATION_SUBMITTED', model_name='LoanApplication',
        object_id=str(application.pk), old_value=None,
        new_value={
            'queue_sequence': application.queue_sequence,
            'member': member.employee_id, 'amount': str(amount),
            'tenor_months': application.tenor_months,
            'guarantor': guarantor.employee_id,
        },
    )
    return application


def decide_application(application, decision: str, reason: str, user):
    """
    Record the Loan Committee decision or Manager's final sign-off.
    Committee decisions are limited to the FCFS head QUEUED application.
    """
    from accounts.models import Role
    from loans.models import LoanApplication

    decision = (decision or '').strip().upper()
    if decision not in ('APPROVED', 'REJECTED'):
        raise ValidationError('Decision must be APPROVED or REJECTED.')
    if decision == 'REJECTED' and not (reason or '').strip():
        raise ValidationError('A rejection reason is required.')

    if user.role == Role.LOAN_COMMITTEE:
        if application.status != LoanApplication.Status.QUEUED:
            raise ValidationError(
                f'Only QUEUED applications can receive a committee decision; '
                f'this one is {application.status}.'
            )
        head = queue_head()
        if head is None or head.pk != application.pk:
            position = (
                LoanApplication.objects.filter(
                    status=LoanApplication.Status.QUEUED,
                    queue_sequence__lt=application.queue_sequence,
                ).count() + 1
            )
            raise ValidationError(
                f'BR10: applications are decided strictly first-come, first-served; '
                f'this application is at position {position} of the queue.'
            )
        approved_status = LoanApplication.Status.COMMITTEE_APPROVED
    elif user.role == Role.MANAGER:
        if application.status != LoanApplication.Status.COMMITTEE_APPROVED:
            raise ValidationError(
                f'Only committee-approved applications can receive manager sign-off; '
                f'this one is {application.status}.'
            )
        approved_status = LoanApplication.Status.APPROVED
    else:
        raise ValidationError('Only the Loan Committee or Manager may decide an application.')

    old_status = application.status
    application.status = (
        approved_status if decision == 'APPROVED'
        else LoanApplication.Status.REJECTED
    )
    application.decision_reason = (reason or '').strip()
    application.decided_by = user
    application.save()

    audit_write(
        user=user, action='LOAN_DECIDED', model_name='LoanApplication',
        object_id=str(application.pk),
        old_value={'status': old_status},
        new_value={'status': application.status, 'reason': application.decision_reason},
    )
    from notifications.services import send_sms_alert
    if application.status == application.Status.REJECTED:
        event_type = 'LOAN_REJECTED'
        sms_message = (
            f'Your loan application #{application.queue_sequence} was rejected.'
        )
    elif application.status == application.Status.COMMITTEE_APPROVED:
        event_type = 'LOAN_COMMITTEE_APPROVED'
        sms_message = (
            f'Your loan application #{application.queue_sequence} was approved by '
            'the Loan Committee and is pending Manager sign-off.'
        )
    else:
        event_type = 'LOAN_APPROVED'
        sms_message = (
            f'Your loan application #{application.queue_sequence} was approved.'
        )
    send_sms_alert(
        application.member,
        event_type,
        sms_message,
    )
    return application


def postpone_application(application, months: int, user):
    """
    Postpone a QUEUED application once, for 3–12 months (BR12).
    The queue sequence is kept so the member's FCFS position is preserved.
    """
    from loans.models import LoanApplication

    from core.models import AuditLog

    if AuditLog.objects.filter(
        action='LOAN_POSTPONED',
        model_name='LoanApplication',
        object_id=str(application.pk),
    ).exists():
        raise ValidationError('BR12: A loan application may only be postponed once.')
    if application.status != LoanApplication.Status.QUEUED:
        raise ValidationError(
            f'Only QUEUED applications can be postponed; this one is {application.status}.'
        )
    try:
        months = int(months)
    except (TypeError, ValueError):
        raise ValidationError('Postponement months must be a whole number.')
    if not (3 <= months <= 12):
        raise ValidationError('Postponement must be between 3 and 12 months (BR12).')

    today = timezone.localdate()
    month_count = today.month + months
    postponed_until = date(today.year + (month_count - 1) // 12, (month_count - 1) % 12 + 1, 1)

    old_status = application.status
    application.status = LoanApplication.Status.POSTPONED
    application.postponed_until = postponed_until
    application.decision_reason = (
        (application.decision_reason or '') +
        f' | Postponed {months} months until {postponed_until.isoformat()}.'
    ).strip(' |')
    application.decided_by = user
    application.save()

    audit_write(
        user=user, action='LOAN_POSTPONED', model_name='LoanApplication',
        object_id=str(application.pk),
        old_value={'status': old_status},
        new_value={'status': application.status, 'until': postponed_until.isoformat()},
    )
    return application


# ---------------------------------------------------------------------------
# Disbursement (BR7) and schedules
# ---------------------------------------------------------------------------

def _add_months(start: date, months: int) -> date:
    total = (start.year * 12 + start.month - 1) + months
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)


def build_amortization_schedule(principal: Decimal, annual_rate: Decimal,
                                tenor: int, start_date: date):
    """
    Monthly reducing-balance amortization with Decimal-only arithmetic.
    Returns a list of dicts: installment_no, due_date, amount_due,
    principal_component, interest_component. Principal components sum
    exactly to the principal (last row absorbs rounding).
    """
    principal = _q(principal)
    monthly_rate = annual_rate / Decimal('100') / Decimal('12')
    n = int(tenor)
    if monthly_rate == 0:
        payment = _q(principal / Decimal(n))
    else:
        factor = (Decimal('1') + monthly_rate) ** (-n)
        payment = _q(principal * monthly_rate / (Decimal('1') - factor))

    rows = []
    balance = principal
    principal_sum = Decimal('0.00')
    for k in range(1, n + 1):
        interest = _q(balance * monthly_rate)
        principal_part = payment - interest
        if k == n:
            principal_part = balance
            payment = _q(principal_part + interest)
        principal_part = _q(principal_part)
        rows.append({
            'installment_no': k,
            'due_date': _add_months(start_date, k),
            'amount_due': payment,
            'principal_component': principal_part,
            'interest_component': _q(payment - principal_part),
        })
        balance -= principal_part
        principal_sum += principal_part
    return rows


def disburse_loan(application, cheque_number, cheque_date,
                  chairman, vice_chairman, cashier_or_accountant, user):
    """
    Record the CBE cheque disbursement (BR7) and generate the repayment
    schedule. Runs inside transaction.atomic(). Returns the cheque record.
    """
    from loans.models import ChequeDisbursement, LoanApplication, RepaymentSchedule

    if application.status != LoanApplication.Status.APPROVED:
        raise ValidationError(
            f'Only APPROVED loans can be disbursed; this one is {application.status}.'
        )
    cheque_number = (cheque_number or '').strip()
    if not cheque_number:
        raise ValidationError('A CBE cheque number is required (BR7).')
    signatories = [chairman, vice_chairman, cashier_or_accountant]
    names = ['Board Chairman', 'Vice Chairman', 'Cashier/Accountant']
    clean_signatories = []
    for label, value in zip(names, signatories):
        cleaned = (value or '').strip()
        if not cleaned:
            raise ValidationError(f'The {label} signatory is required (BR7).')
        clean_signatories.append(cleaned)
    if len(set(clean_signatories)) != 3:
        raise ValidationError('The three cheque signatories must be different officials (BR7).')
    if not cheque_date:
        raise ValidationError('A cheque date is required (BR7).')

    if isinstance(cheque_date, str):
        try:
            cheque_date = date.fromisoformat(cheque_date.strip())
        except ValueError:
            raise ValidationError('A valid cheque date (YYYY-MM-DD) is required (BR7).')

    with transaction.atomic():
        try:
            cheque = ChequeDisbursement.objects.create(
                loan=application,
                cheque_number=cheque_number,
                cheque_date=cheque_date,
                amount=application.requested_amount,
                chairman=clean_signatories[0],
                vice_chairman=clean_signatories[1],
                cashier_or_accountant=clean_signatories[2],
                recorded_by=user,
            )
        except Exception as exc:
            if 'unique' in str(exc).lower() or 'UNIQUE' in str(exc):
                raise ValidationError(
                    f'Cheque number {cheque_number} has already been recorded (BR7).'
                )
            raise

        old_status = application.status
        application.status = LoanApplication.Status.DISBURSED
        application.decided_by = user
        application.save()

        rate = get_config('loan_interest_rate', cast=Decimal)
        rows = build_amortization_schedule(
            application.requested_amount, rate,
            application.tenor_months, cheque_date,
        )
        RepaymentSchedule.objects.bulk_create([
            RepaymentSchedule(loan=application, **row) for row in rows
        ])

        audit_write(
            user=user, action='LOAN_DISBURSED', model_name='LoanApplication',
            object_id=str(application.pk),
            old_value={'status': old_status},
            new_value={
                'status': application.status,
                'cheque_number': cheque.cheque_number,
                'amount': str(cheque.amount),
                'schedule_rows': len(rows),
            },
        )
        from notifications.services import send_sms_alert
        send_sms_alert(
            application.member,
            'LOAN_DISBURSED',
            f'Loan {application.requested_amount} ETB was disbursement via CBE cheque {cheque.cheque_number}.',
        )
    return cheque


def payoff_figure(application) -> Decimal:
    """
    BR11: early/full settlement charges the outstanding principal only —
    no unearned interest. Returns the sum of unpaid principal components.
    """
    from loans.models import LoanApplication, RepaymentSchedule

    if application.status != LoanApplication.Status.DISBURSED:
        return Decimal('0.00')
    total = RepaymentSchedule.objects.filter(
        loan=application, paid=False,
    ).aggregate(total=Sum('principal_component'))['total']
    return _q(total or Decimal('0.00'))


def next_installment(application):
    """The earliest unpaid schedule row for a disbursed loan, or None."""
    from loans.models import RepaymentSchedule

    return (
        RepaymentSchedule.objects.filter(loan=application, paid=False)
        .order_by('installment_no')
        .first()
    )


def record_installment_payment(loan, installment_id=None, user=None, payment_ref=''):
    """Mark one unpaid installment paid and settle a fully repaid loan."""
    from loans.models import LoanApplication, RepaymentSchedule

    with transaction.atomic():
        locked_loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if locked_loan.status != LoanApplication.Status.DISBURSED:
            raise ValidationError('Only a disbursed loan can receive repayment.')
        schedule_qs = RepaymentSchedule.objects.select_for_update().filter(
            loan=locked_loan, paid=False
        )
        if installment_id is not None:
            installment = schedule_qs.filter(pk=installment_id).first()
        else:
            installment = schedule_qs.order_by('installment_no').first()
        if installment is None:
            raise ValidationError('There are no unpaid installments for this loan.')

        installment.paid = True
        installment.paid_date = timezone.localdate()
        installment.save(update_fields=['paid', 'paid_date'])
        total_collected = _q(installment.amount_due + installment.penalty_amount)
        audit_write(
            user=user, action='LOAN_INSTALLMENT_PAID', model_name='RepaymentSchedule',
            object_id=str(installment.pk), old_value={'paid': False},
            new_value={
                'paid': True, 'loan_id': locked_loan.pk,
                'installment_no': installment.installment_no,
                'installment_amount': str(installment.amount_due),
                'penalty_amount': str(installment.penalty_amount),
                'total_collected': str(total_collected),
                'paid_date': installment.paid_date.isoformat(),
                'payment_ref': payment_ref,
            },
        )
        if not RepaymentSchedule.objects.filter(loan=locked_loan, paid=False).exists():
            locked_loan.status = LoanApplication.Status.SETTLED
            locked_loan.save(update_fields=['status'])
            audit_write(
                user=user, action='LOAN_SETTLED', model_name='LoanApplication',
                object_id=str(locked_loan.pk), old_value={'status': LoanApplication.Status.DISBURSED},
                new_value={'status': LoanApplication.Status.SETTLED, 'reason': 'installments_paid'},
            )
        loan.status = locked_loan.status
        from notifications.services import send_sms_alert
        send_sms_alert(
            locked_loan.member,
            'LOAN_INSTALLMENT_PAID',
            f'Loan installment #{installment.installment_no} payment of '
            f'{total_collected} ETB was collected, including any overdue penalty.',
        )
    return installment


def settle_loan_early(loan, user=None, payment_ref=''):
    """Settle a disbursed loan at its unpaid principal balance (BR11)."""
    from loans.models import LoanApplication, RepaymentSchedule

    with transaction.atomic():
        locked_loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if locked_loan.status != LoanApplication.Status.DISBURSED:
            raise ValidationError('Only a disbursed loan can be settled.')
        amount = payoff_figure(locked_loan)
        rows = RepaymentSchedule.objects.select_for_update().filter(
            loan=locked_loan, paid=False,
        )
        today = timezone.localdate()
        for row in rows:
            row.paid = True
            row.paid_date = today
            row.interest_component = Decimal('0.00')
            row.amount_due = row.principal_component
            row.save(update_fields=['paid', 'paid_date', 'interest_component', 'amount_due'])
        locked_loan.status = LoanApplication.Status.SETTLED
        locked_loan.save(update_fields=['status'])
        audit_write(
            user=user, action='LOAN_EARLY_SETTLED', model_name='LoanApplication',
            object_id=str(locked_loan.pk),
            old_value={'status': LoanApplication.Status.DISBURSED},
            new_value={
                'status': LoanApplication.Status.SETTLED,
                'principal_paid': str(amount),
                'reason': 'early_settlement',
                'payment_ref': payment_ref,
            },
        )
        from notifications.services import send_sms_alert
        send_sms_alert(
            locked_loan.member,
            'LOAN_EARLY_SETTLEMENT',
            f'Your loan was settled early for {amount} ETB principal.',
        )
        loan.status = locked_loan.status
    return amount


def apply_overdue_penalties_and_requeue(user):
    """Re-queue matured postponements and apply overdue penalties (BR12/BR13)."""
    from loans.models import LoanApplication, RepaymentSchedule

    today = timezone.localdate()
    requeued = 0
    with transaction.atomic():
        postponed = LoanApplication.objects.select_for_update().filter(
            status=LoanApplication.Status.POSTPONED,
            postponed_until__lte=today,
        )
        for application in postponed:
            old_status = application.status
            application.status = LoanApplication.Status.QUEUED
            application.save(update_fields=['status'])
            requeued += 1
            audit_write(
                user=user, action='LOAN_REQUEUED', model_name='LoanApplication',
                object_id=str(application.pk),
                old_value={'status': old_status},
                new_value={'status': LoanApplication.Status.QUEUED},
            )

        penalized = 0
        overdue_rows = RepaymentSchedule.objects.select_for_update().filter(
            loan__status=LoanApplication.Status.DISBURSED,
            paid=False,
            due_date__lt=today,
        ).select_related('loan')
        for row in overdue_rows:
            grace_until = row.loan.grace_period_until
            if grace_until is not None and today <= grace_until:
                continue
            if row.penalty_amount == Decimal('0.00'):
                monthly_principal = row.principal_component
                row.penalty_amount = _q(monthly_principal * Decimal('0.02'))
                row.save(update_fields=['penalty_amount'])
                penalized += 1
                audit_write(
                    user=user, action='LOAN_OVERDUE_PENALTY', model_name='RepaymentSchedule',
                    object_id=str(row.pk),
                    old_value={'penalty_amount': '0.00'},
                    new_value={'penalty_amount': str(row.penalty_amount)},
                )
    return {'requeued': requeued, 'penalized': penalized}


def grant_hardship_grace_period(loan, until_date, user):
    """Grant a committee-approved grace period for an overdue loan (BR13)."""
    from loans.models import LoanApplication

    if isinstance(until_date, str):
        until_date = date.fromisoformat(until_date)
    if until_date < timezone.localdate():
        raise ValidationError('Grace period end date must be today or in the future.')
    if loan.status != LoanApplication.Status.DISBURSED:
        raise ValidationError('A grace period can only be granted for a disbursed loan.')

    with transaction.atomic():
        locked = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        old = locked.grace_period_until
        locked.grace_period_until = until_date
        locked.save(update_fields=['grace_period_until'])
        audit_write(
            user=user, action='LOAN_GRACE_PERIOD_GRANTED', model_name='LoanApplication',
            object_id=str(locked.pk),
            old_value={'grace_period_until': old.isoformat() if old else None},
            new_value={'grace_period_until': until_date.isoformat()},
        )
        loan.grace_period_until = until_date
    return loan


def recover_default_from_guarantor(loan, user, outstanding_amount=None):
    """Recover outstanding principal from guarantor savings and mark loan defaulted."""
    from loans.models import LoanApplication, RepaymentSchedule
    from savings.services import deduct_savings_balances

    if loan.status != LoanApplication.Status.DISBURSED:
        raise ValidationError('Only a disbursed loan can be marked as defaulted.')
    if loan.guarantor is None:
        raise ValidationError('No guarantor is available for default recovery.')

    with transaction.atomic():
        locked = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        old_status = locked.status
        outstanding = (
            payoff_figure(locked) if outstanding_amount is None
            else _q(Decimal(outstanding_amount))
        )
        if outstanding < 0:
            raise ValidationError('The outstanding recovery amount cannot be negative.')
        remaining = deduct_savings_balances(
            locked.guarantor,
            outstanding,
            user,
            f'Guarantor default recovery for loan #{locked.queue_sequence}',
        )
        recovered = _q(outstanding - remaining)
        today = timezone.localdate()
        RepaymentSchedule.objects.filter(loan=locked, paid=False).update(
            paid=True, paid_date=today,
        )
        locked.status = LoanApplication.Status.DEFAULTED
        locked.save(update_fields=['status'])
        audit_write(
            user=user, action='LOAN_DEFAULTED_GUARANTOR_LIABLE', model_name='LoanApplication',
            object_id=str(locked.pk),
            old_value={'status': old_status},
            new_value={
                'status': LoanApplication.Status.DEFAULTED,
                'guarantor': locked.guarantor.employee_id,
                'outstanding': str(outstanding),
                'recovered': str(recovered),
                'unrecovered': str(remaining),
            },
        )
        from notifications.services import send_sms_alert
        send_sms_alert(
            locked.guarantor,
            'GUARANTOR_DEFAULT_RECOVERY',
            f'ETB {recovered} was recovered from your savings for defaulted loan '
            f'#{locked.queue_sequence}. Unrecovered principal: ETB {remaining}.',
        )
        loan.status = locked.status
    return locked


def member_queue_position(member):
    """1-based FCFS position of the member's QUEUED application, or None."""
    from loans.models import LoanApplication

    application = LoanApplication.objects.filter(
        member=member, status=LoanApplication.Status.QUEUED,
    ).first()
    if application is None:
        return None
    return (
        LoanApplication.objects.filter(
            status=LoanApplication.Status.QUEUED,
            queue_sequence__lt=application.queue_sequence,
        ).count() + 1
    )
