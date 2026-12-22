"""
loans/services.py
-----------------
Business-rule service functions for the loans app.

calculate_max_loan_amount(member)  – BR3 + BR4: 6× multiplier, ceiling cap
validate_loan_tenor(months)        – BR5: 12–60 month tenor range
validate_loan_eligibility(member)  – BR8: 6-month minimum membership
"""
from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError

from core.constants import (
    LOAN_AMOUNT_MULTIPLIER,
    LOAN_MIN_MEMBERSHIP_MONTHS,
    LOAN_TENOR_MAX_MONTHS,
    LOAN_TENOR_MIN_MONTHS,
)


def calculate_max_loan_amount(member) -> Decimal:
    """
    Return the maximum loan amount this member is eligible to borrow.

    Formula (BR3): 6 × (voluntary_savings_balance + share_capital_balance)
    Cap (BR4):     min(formula_result, loan_ceiling from SystemConfiguration)

    All arithmetic uses Decimal; no float is used.

    Args:
        member: A core.models.Member instance.

    Returns:
        Decimal — the lesser of the formula result and the configured ceiling.

    Raises:
        ValueError: if member.status is not ACTIVE.
    """
    from core.models import Member
    from core.services import get_config

    if member.status != Member.Status.ACTIVE:
        raise ValueError(
            f'calculate_max_loan_amount requires an ACTIVE member; '
            f'got status={member.status!r}.'
        )

    # Read balances from the savings ledger.
    # Phase 1 stubs: balances default to Decimal('0.00') until the savings
    # app ledger is implemented in a later phase.
    voluntary_savings_balance = _get_voluntary_savings_balance(member)
    share_capital_balance = _get_share_capital_balance(member)

    formula_result = LOAN_AMOUNT_MULTIPLIER * (
        voluntary_savings_balance + share_capital_balance
    )

    loan_ceiling = get_config('loan_ceiling', cast=Decimal)
    return min(formula_result, loan_ceiling)


def _get_voluntary_savings_balance(member) -> Decimal:
    """
    Return the member's current voluntary savings balance.
    Phase 1 stub — returns Decimal('0.00') until savings ledger is built.
    """
    # TODO (savings phase): query SavingsAccount.voluntary_balance for this member
    return Decimal('0.00')


def _get_share_capital_balance(member) -> Decimal:
    """
    Return the member's current share capital balance.
    Phase 1 stub — returns Decimal('0.00') until savings ledger is built.
    """
    # TODO (savings phase): query SavingsAccount.share_capital_balance for this member
    return Decimal('0.00')


def validate_loan_tenor(months: int) -> None:
    """
    Validate that a loan tenor value falls within the permitted range (BR5).

    Args:
        months: Proposed number of monthly installments.

    Raises:
        ValidationError: if months < 12 or months > 60.
    """
    if not (LOAN_TENOR_MIN_MONTHS <= months <= LOAN_TENOR_MAX_MONTHS):
        raise ValidationError(
            f'Loan tenor must be between {LOAN_TENOR_MIN_MONTHS} and '
            f'{LOAN_TENOR_MAX_MONTHS} months inclusive (BR5). '
            f'Got {months}.'
        )


def validate_loan_eligibility(member) -> None:
    """
    Validate that a member has been active long enough to apply for a loan (BR8).

    Args:
        member: A core.models.Member instance.

    Raises:
        ValidationError: if member.months_active < 6.
    """
    if member.months_active < LOAN_MIN_MEMBERSHIP_MONTHS:
        raise ValidationError(
            f'BR8: A member must have at least {LOAN_MIN_MEMBERSHIP_MONTHS} months '
            f'of active membership before applying for a loan. '
            f'This member has {member.months_active} month(s).'
        )
