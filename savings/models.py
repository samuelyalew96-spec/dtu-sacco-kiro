"""
savings/models.py
-----------------
Per-member balances and the append-style movement ledger for compulsory
savings, voluntary savings, and share capital. Business rules live in
savings/services.py; models hold schema and field-level validation only.
"""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class SavingsAccount(models.Model):
    """Balances for one cooperative member (one account per member)."""

    member = models.OneToOneField(
        'core.Member',
        on_delete=models.CASCADE,
        related_name='savings_account',
    )
    compulsory_balance = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0.00'),
    )
    voluntary_balance = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0.00'),
    )
    share_capital_balance = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0.00'),
    )

    class Meta:
        ordering = ['member__employee_id']
        verbose_name = 'Savings Account'

    def __str__(self):
        return f'SavingsAccount({self.member.employee_id})'


class SavingsTransaction(models.Model):
    """One ledger row for a movement against a member balance."""

    class TxnType(models.TextChoices):
        DEPOSIT = 'DEPOSIT', 'Deposit'
        WITHDRAWAL = 'WITHDRAWAL', 'Withdrawal'
        PAYROLL_DEDUCTION = 'PAYROLL_DEDUCTION', 'Payroll deduction'
        INTEREST_CREDIT = 'INTEREST_CREDIT', 'Interest credit'
        DIVIDEND = 'DIVIDEND', 'Dividend'

    class Category(models.TextChoices):
        COMPULSORY = 'COMPULSORY', 'Compulsory savings'
        VOLUNTARY = 'VOLUNTARY', 'Voluntary savings'
        SHARE = 'SHARE', 'Share capital'

    account = models.ForeignKey(
        SavingsAccount,
        on_delete=models.CASCADE,
        related_name='transactions',
    )
    txn_type = models.CharField(max_length=25, choices=TxnType.choices)
    balance_category = models.CharField(max_length=10, choices=Category.choices)
    amount = models.DecimalField(
        max_digits=15, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    reference = models.CharField(max_length=200)
    period_month = models.CharField(max_length=7, null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='savings_transactions_created',
    )

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Savings Transaction'

    def __str__(self):
        return f'{self.txn_type}/{self.balance_category} {self.amount} ({self.reference})'
