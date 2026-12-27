"""
savings/services.py
-------------------
Business-rule service functions for the savings app.

All monetary arithmetic uses Decimal; every mutation posts a SavingsTransaction
ledger row and an AuditLog entry. Payroll imports run inside atomic blocks.
"""
from __future__ import annotations

from datetime import date  # noqa: F401  (reserved for period helpers)
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from core.constants import (
    COMPULSORY_SAVINGS_RATIO,
    COMPULSORY_SHARE_RATIO,
)
from core.services import audit_write, get_config

TWO_PLACES = Decimal('0.01')


def _q(value: Decimal) -> Decimal:
    """Quantize to 2 decimal places, ROUND_HALF_UP (steering rule 8.3)."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _parse_amount(raw) -> Decimal:
    """Parse a user-supplied amount into a positive Decimal or raise."""
    try:
        amount = Decimal(str(raw).strip())
    except (InvalidOperation, AttributeError, TypeError):
        raise ValidationError('Amount must be a valid decimal number.')
    if amount <= 0:
        raise ValidationError('Amount must be greater than zero.')
    return amount


def get_or_create_account(member):
    """Return the member's SavingsAccount, creating it on first posting."""
    from savings.models import SavingsAccount

    account = SavingsAccount.objects.filter(member=member).first()
    if account is None:
        account = SavingsAccount.objects.create(member=member)
    return account


def _post(account, txn_type, category, amount, reference, created_by, period_month=None):
    """Insert one ledger row for a posted movement."""
    from savings.models import SavingsTransaction

    return SavingsTransaction.objects.create(
        account=account,
        txn_type=txn_type,
        balance_category=category,
        amount=_q(amount),
        reference=reference[:200],
        period_month=period_month,
        created_by=created_by,
    )


def record_voluntary_deposit(member, amount, user):
    """
    Cashier counter deposit into voluntary savings (FR3/UC4).
    Returns the created SavingsTransaction.
    """
    from savings.models import SavingsTransaction

    amount = _parse_amount(amount)
    account = get_or_create_account(member)
    account.voluntary_balance += _q(amount)
    account.save()

    txn = _post(
        account, SavingsTransaction.TxnType.DEPOSIT,
        SavingsTransaction.Category.VOLUNTARY,
        amount, f'Voluntary deposit for {member.employee_id}', user,
    )
    audit_write(
        user=user, action='SAVINGS_DEPOSIT_POSTED', model_name='SavingsTransaction',
        object_id=str(txn.pk), old_value=None,
        new_value={'member': member.employee_id, 'category': 'VOLUNTARY', 'amount': str(_q(amount))},
    )
    from notifications.services import send_sms_alert
    send_sms_alert(member, 'SAVINGS_DEPOSIT', f'Your voluntary savings deposit of {amount} ETB was posted.')
    return txn


def record_voluntary_withdrawal(member, amount, user):
    """
    Cashier counter withdrawal from voluntary savings.
    Rejects amounts that are non-positive or exceed the available balance.
    """
    from savings.models import SavingsTransaction

    amount = _parse_amount(amount)
    account = get_or_create_account(member)
    if amount > account.voluntary_balance:
        raise ValidationError(
            f'Withdrawal refused: requested {amount} ETB exceeds the available '
            f'voluntary balance of {account.voluntary_balance} ETB.'
        )

    account.voluntary_balance -= _q(amount)
    account.save()

    txn = _post(
        account, SavingsTransaction.TxnType.WITHDRAWAL,
        SavingsTransaction.Category.VOLUNTARY,
        amount, f'Voluntary withdrawal for {member.employee_id}', user,
    )
    audit_write(
        user=user, action='SAVINGS_WITHDRAWAL_POSTED', model_name='SavingsTransaction',
        object_id=str(txn.pk), old_value=None,
        new_value={'member': member.employee_id, 'category': 'VOLUNTARY', 'amount': str(_q(amount))},
    )
    from notifications.services import send_sms_alert
    send_sms_alert(member, 'SAVINGS_WITHDRAWAL', f'Your voluntary savings withdrawal of {amount} ETB was posted.')
    return txn


def _month_already_imported(account, month: str) -> bool:
    from savings.models import SavingsTransaction

    return SavingsTransaction.objects.filter(
        account=account,
        txn_type=SavingsTransaction.TxnType.PAYROLL_DEDUCTION,
        period_month=month,
    ).exists()


def apply_payroll_deduction(member, gross_amount, month: str, user):
    """
    Post one member's monthly payroll deduction (BR2).

    The declared deduction must meet the 10% compulsory floor derived from
    Member.gross_salary; it is split 70% compulsory savings / 30% share
    capital using core.constants ratios.
    Duplicate months for the same member are rejected.
    """
    from savings.models import SavingsTransaction

    declared = _parse_amount(gross_amount)
    floor = _q(member.gross_salary * Decimal('0.10'))
    if declared < floor:
        raise ValidationError(
            f'BR2: Payroll deduction {declared} ETB is below the required '
            f'10% gross-salary minimum of {floor} ETB.'
        )
    deduction = declared

    account = get_or_create_account(member)
    if _month_already_imported(account, month):
        raise ValidationError(
            f'Payroll month {month} was already imported for member {member.employee_id}.'
        )

    compulsory_part = _q(deduction * COMPULSORY_SAVINGS_RATIO)
    share_part = _q(deduction * COMPULSORY_SHARE_RATIO)
    # Absorb rounding drift into the compulsory share so the parts sum exactly.
    compulsory_part += _q(deduction - compulsory_part - share_part)

    account.compulsory_balance += compulsory_part
    account.share_capital_balance += share_part
    account.save()

    txn = _post(
        account, SavingsTransaction.TxnType.PAYROLL_DEDUCTION,
        SavingsTransaction.Category.COMPULSORY,
        compulsory_part, f'Payroll deduction {month} for {member.employee_id}', user,
        period_month=month,
    )
    _post(
        account, SavingsTransaction.TxnType.PAYROLL_DEDUCTION,
        SavingsTransaction.Category.SHARE,
        share_part, f'Payroll share-capital credit {month} for {member.employee_id}', user,
        period_month=month,
    )
    audit_write(
        user=user, action='PAYROLL_DEDUCTION_POSTED', model_name='SavingsTransaction',
        object_id=str(txn.pk), old_value=None,
        new_value={
            'member': member.employee_id, 'month': month,
            'deduction': str(deduction),
            'compulsory_part': str(compulsory_part), 'share_part': str(share_part),
        },
    )
    from notifications.services import send_sms_alert
    send_sms_alert(member, 'PAYROLL_DEDUCTION', f'Payroll deduction of {deduction} ETB was posted for {month}.')
    return txn


def record_missed_compulsory_deposit(member, amount, missed_month, user):
    """Post a missed compulsory monthly contribution only when no loan is active."""
    from loans.models import LoanApplication
    from loans.services import ACTIVE_STATUSES

    if LoanApplication.objects.filter(
        member=member, status__in=ACTIVE_STATUSES
    ).exists():
        raise ValidationError(
            'A missed compulsory deposit cannot be paid while an active loan '
            'or loan application exists.'
        )
    return apply_payroll_deduction(member, amount, missed_month, user)


def deduct_savings_balances(member, amount, user, reference):
    """Withdraw an amount from voluntary, compulsory, then share-capital balances."""
    from savings.models import SavingsAccount, SavingsTransaction

    try:
        remaining = _q(Decimal(str(amount)))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('Recovery amount must be a valid decimal number.')
    if remaining < 0:
        raise ValidationError('Recovery amount cannot be negative.')
    if remaining == 0:
        return remaining

    with transaction.atomic():
        account, _ = SavingsAccount.objects.get_or_create(member=member)
        account = SavingsAccount.objects.select_for_update().get(pk=account.pk)
        category_fields = (
            (SavingsTransaction.Category.VOLUNTARY, 'voluntary_balance'),
            (SavingsTransaction.Category.COMPULSORY, 'compulsory_balance'),
            (SavingsTransaction.Category.SHARE, 'share_capital_balance'),
        )
        for category, field_name in category_fields:
            balance = getattr(account, field_name)
            withdrawn = min(balance, remaining)
            if withdrawn <= 0:
                continue
            setattr(account, field_name, balance - withdrawn)
            txn = _post(
                account,
                SavingsTransaction.TxnType.WITHDRAWAL,
                category,
                withdrawn,
                reference,
                user,
            )
            audit_write(
                user=user,
                action='SAVINGS_WITHDRAWAL_POSTED',
                model_name='SavingsTransaction',
                object_id=str(txn.pk),
                old_value=None,
                new_value={
                    'member': member.employee_id,
                    'category': category,
                    'amount': str(_q(withdrawn)),
                    'reference': reference,
                },
            )
            remaining = _q(remaining - withdrawn)
            if remaining == 0:
                break
        account.save()
    return remaining


def import_payroll_sheet(workbook, month: str, user):
    """
    Import a DTU Finance .xlsx deduction sheet (openpyxl workbook).

    Expected sheet layout: header row, then rows of (employee_id, gross_amount).
    The whole batch is validated first and then posted atomically; any invalid
    row or duplicate month aborts the import without writing anything.
    Returns a summary dict: rows, compulsory_total, share_total.
    """
    from core.models import Member
    from savings.models import SavingsTransaction

    from core.models import Member
    from loans.models import LoanApplication
    from loans.services import record_installment_payment
    from notifications.services import send_sms_alert

    sheet = workbook.active
    header = [str(v).strip().lower() if v is not None else '' for v in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))]
    loan_repayment_index = None
    for index, name in enumerate(header):
        if name in ('loan_repayment', 'loan repayment', 'loan_deduction'):
            loan_repayment_index = index
            break

    rows = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if row is None or all(cell in (None, '') for cell in row):
            continue
        employee_id = str(row[0]).strip() if row[0] is not None else ''
        amount_raw = row[1]
        loan_repayment = row[loan_repayment_index] if loan_repayment_index is not None and loan_repayment_index < len(row) else None
        if not employee_id:
            raise ValidationError('Payroll sheet contains a row with an empty employee ID.')
        rows.append((employee_id, amount_raw, loan_repayment))

    if not rows:
        raise ValidationError('The payroll sheet contains no data rows.')

    resolved = []
    seen_ids = set()
    for employee_id, amount_raw, loan_repayment in rows:
        if employee_id in seen_ids:
            raise ValidationError(f'Duplicate member row in sheet: {employee_id}.')
        seen_ids.add(employee_id)

        member = Member.objects.filter(employee_id=employee_id).first()
        if member is None:
            raise ValidationError(f'Unknown employee ID in payroll sheet: {employee_id}.')
        if member.status != Member.Status.ACTIVE:
            raise ValidationError(
                f'Member {employee_id} is not active; payroll rows require ACTIVE members.'
            )
        account = get_or_create_account(member)
        if _month_already_imported(account, month):
            raise ValidationError(
                f'Payroll month {month} was already imported for member {employee_id}.'
            )
        resolved.append((member, amount_raw, loan_repayment))

    compulsory_total = Decimal('0.00')
    share_total = Decimal('0.00')
    loan_repayment_total = Decimal('0.00')
    with transaction.atomic():
        for member, amount_raw, loan_repayment in resolved:
            amount = _parse_amount(amount_raw)
            floor = _q(member.gross_salary * Decimal('0.10'))
            if amount < floor:
                raise ValidationError(
                    f'BR2: Payroll deduction {amount} ETB for {member.employee_id} '
                    f'is below the required 10% gross-salary minimum of {floor} ETB.'
                )
            deduction = amount
            compulsory_part = _q(deduction * COMPULSORY_SAVINGS_RATIO)
            share_part = _q(deduction * COMPULSORY_SHARE_RATIO)
            compulsory_part += _q(deduction - compulsory_part - share_part)
            compulsory_total += compulsory_part
            share_total += share_part
            apply_payroll_deduction(member, amount, month, user)

            loan = LoanApplication.objects.filter(
                member=member, status=LoanApplication.Status.DISBURSED
            ).first()
            if loan is not None:
                should_deduct = loan_repayment not in (None, '')
                if should_deduct:
                    try:
                        parsed_repayment = _parse_amount(loan_repayment)
                    except ValidationError:
                        parsed_repayment = None
                else:
                    # When no repayment column is supplied, deduct the earliest
                    # installment whose due date is in the imported month.
                    from datetime import date
                    year, mon = (int(part) for part in month.split('-', 1))
                    from calendar import monthrange
                    last_day = date(year, mon, monthrange(year, mon)[1])
                    parsed_repayment = None
                    installment = loan.schedule.filter(
                        paid=False, due_date__lte=last_day
                    ).order_by('due_date').first()
                    if installment is not None:
                        parsed_repayment = installment.amount_due
                if parsed_repayment is not None:
                    installment = record_installment_payment(
                        loan, getattr(loan.schedule.filter(paid=False).order_by('installment_no').first(), 'pk', None),
                        user, f'Payroll deduction {month}',
                    )
                    loan_repayment_total += parsed_repayment
                    send_sms_alert(member, 'LOAN_REPAYMENT', f'Loan installment {installment.installment_no} paid via payroll.')

    return {
        'rows': len(resolved),
        'compulsory_total': _q(compulsory_total),
        'share_total': _q(share_total),
        'loan_repayment_total': _q(loan_repayment_total),
    }


def credit_voluntary_interest(member, user):
    """
    Credit annual voluntary-savings interest (7 % default) using the
    configured rate. Returns the created ledger row.
    """
    from savings.models import SavingsTransaction

    account = get_or_create_account(member)
    rate = get_config('voluntary_savings_interest_rate', cast=Decimal)
    interest = _q(account.voluntary_balance * rate / Decimal('100'))
    if interest <= 0:
        return None

    account.voluntary_balance += interest
    account.save()

    txn = _post(
        account, SavingsTransaction.TxnType.INTEREST_CREDIT,
        SavingsTransaction.Category.VOLUNTARY,
        interest, f'Voluntary savings interest at {rate}%', user,
    )
    audit_write(
        user=user, action='VOLUNTARY_INTEREST_CREDITED', model_name='SavingsTransaction',
        object_id=str(txn.pk), old_value=None,
        new_value={'member': member.employee_id, 'interest': str(interest), 'rate': str(rate)},
    )
    return txn


def credit_voluntary_interest_for_active_members(user):
    """Credit configured voluntary interest to all ACTIVE member accounts."""
    from core.models import Member

    with transaction.atomic():
        credited = sum(
            1 for member in Member.objects.filter(status=Member.Status.ACTIVE).order_by('pk')
            if credit_voluntary_interest(member, user) is not None
        )
    audit_write(
        user=user, action='VOLUNTARY_INTEREST_BATCH_CREDITED',
        model_name='Member', object_id='ACTIVE_MEMBERS',
        old_value=None, new_value={'members_credited': credited},
    )
    return credited


def allocate_dividends(net_surplus, user):
    """
    Allocate the annual net surplus proportionally to member share capital,
    gated by the dividend_distribution_enabled configuration flag.
    Returns the number of members credited.
    """
    from savings.models import SavingsTransaction

    surplus = _parse_amount(net_surplus)
    if get_config('dividend_distribution_enabled') != 'True':
        raise ValidationError(
            'Dividend distribution is disabled in the system configuration.'
        )

    accounts = _all_share_accounts()

    total_shares = sum((acc.share_capital_balance for acc in accounts), Decimal('0.00'))
    if total_shares <= 0:
        raise ValidationError('No share capital on record; dividends cannot be allocated.')

    credited = 0
    with transaction.atomic():
        allocated = Decimal('0.00')
        for index, acc in enumerate(accounts):
            is_last = index == len(accounts) - 1
            if is_last:
                share_of_surplus = _q(surplus - allocated)
            else:
                share_of_surplus = _q(surplus * acc.share_capital_balance / total_shares)
                allocated += share_of_surplus
            if share_of_surplus <= 0:
                continue
            acc.share_capital_balance += share_of_surplus
            acc.save()
            _post(
                acc, SavingsTransaction.TxnType.DIVIDEND,
                SavingsTransaction.Category.SHARE,
                share_of_surplus,
                f'Dividend allocation on shares for {acc.member.employee_id}', user,
            )
            credited += 1

    audit_write(
        user=user, action='DIVIDENDS_ALLOCATED', model_name='SavingsTransaction',
        object_id='-', old_value=None,
        new_value={'net_surplus': str(_q(surplus)), 'members_credited': credited},
    )
    return credited


def _all_share_accounts():
    """All savings accounts belonging to ACTIVE members (dividend pool)."""
    from core.models import Member
    from savings.models import SavingsAccount

    return list(
        SavingsAccount.objects.filter(member__status=Member.Status.ACTIVE)
        .select_related('member')
    )


def account_totals():
    """Aggregate balances across all accounts — used by the Accountant dashboard."""
    from savings.models import SavingsAccount

    totals = SavingsAccount.objects.aggregate(
        compulsory=Sum('compulsory_balance'),
        voluntary=Sum('voluntary_balance'),
        share=Sum('share_capital_balance'),
    )
    return {
        'compulsory': totals['compulsory'] or Decimal('0.00'),
        'voluntary': totals['voluntary'] or Decimal('0.00'),
        'share': totals['share'] or Decimal('0.00'),
    }
