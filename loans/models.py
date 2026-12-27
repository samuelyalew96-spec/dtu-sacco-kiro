"""
loans/models.py
----------------
Loan applications with their FCFS queue, CBE cheque disbursement records
(BR7), and repayment schedules. Business rules live in loans/services.py.
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class LoanApplication(models.Model):
    """A member loan request moving through the FCFS queue."""

    class Status(models.TextChoices):
        QUEUED = 'QUEUED', 'Queued'
        POSTPONED = 'POSTPONED', 'Postponed'
        COMMITTEE_APPROVED = 'COMMITTEE_APPROVED', 'Committee Approved (Pending Manager)'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        DISBURSED = 'DISBURSED', 'Disbursed'
        SETTLED = 'SETTLED', 'Settled'
        DEFAULTED = 'DEFAULTED', 'Defaulted'

    member = models.ForeignKey(
        'core.Member',
        on_delete=models.CASCADE,
        related_name='loan_applications',
    )
    requested_amount = models.DecimalField(
        max_digits=15, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    tenor_months = models.IntegerField()
    guarantor = models.ForeignKey(
        'core.Member',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='guaranteed_loans',
    )
    spousal_consent = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED,
    )
    queue_sequence = models.IntegerField(unique=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decision_reason = models.TextField(blank=True, default='')
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='loan_decisions',
    )
    postponed_until = models.DateField(null=True, blank=True)
    grace_period_until = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['queue_sequence']
        verbose_name = 'Loan Application'

    def clean(self):
        from core.constants import LOAN_TENOR_MAX_MONTHS, LOAN_TENOR_MIN_MONTHS

        if self.requested_amount is not None and self.requested_amount <= 0:
            raise ValidationError({'requested_amount': 'Requested amount must be positive.'})
        if self.tenor_months is not None and not (
            LOAN_TENOR_MIN_MONTHS <= self.tenor_months <= LOAN_TENOR_MAX_MONTHS
        ):
            raise ValidationError(
                {'tenor_months': 'Tenor must be 12–60 monthly installments (BR5).'}
            )
        if self.guarantor is not None and self.guarantor_id == self.member_id:
            raise ValidationError({'guarantor': 'A member cannot guarantee their own loan.'})

    def __str__(self):
        return f'#{self.queue_sequence} {self.member.employee_id} {self.requested_amount} ETB ({self.status})'


class ChequeDisbursement(models.Model):
    """CBE cheque record for a disbursed loan (BR7 — no cash disbursements)."""

    loan = models.OneToOneField(
        LoanApplication,
        on_delete=models.CASCADE,
        related_name='cheque',
    )
    cheque_number = models.CharField(max_length=50, unique=True)
    cheque_date = models.DateField()
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    chairman = models.CharField(max_length=200)
    vice_chairman = models.CharField(max_length=200)
    cashier_or_accountant = models.CharField(max_length=200)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='cheques_recorded',
    )

    class Meta:
        ordering = ['-cheque_date']
        verbose_name = 'Cheque Disbursement'

    def __str__(self):
        return f'Cheque {self.cheque_number} — {self.amount} ETB'


class RepaymentSchedule(models.Model):
    """Monthly installment rows for a disbursed loan."""

    loan = models.ForeignKey(
        LoanApplication,
        on_delete=models.CASCADE,
        related_name='schedule',
    )
    installment_no = models.IntegerField()
    due_date = models.DateField()
    amount_due = models.DecimalField(max_digits=15, decimal_places=2)
    principal_component = models.DecimalField(max_digits=15, decimal_places=2)
    interest_component = models.DecimalField(max_digits=15, decimal_places=2)
    paid = models.BooleanField(default=False)
    paid_date = models.DateField(null=True, blank=True)
    penalty_amount = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0.00'),
    )

    class Meta:
        ordering = ['installment_no']
        verbose_name = 'Repayment Schedule'

    def __str__(self):
        return f'Installment {self.installment_no} of loan #{self.loan.queue_sequence}'
