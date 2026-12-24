# loans/tests/test_services.py
from decimal import Decimal

from django.test import TestCase

from accounts.models import Role, User
from core.models import AuditLog, Member
from loans.models import LoanApplication, RepaymentSchedule
from loans.services import record_installment_payment, settle_loan_early


class LoanRepaymentTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_user(
            'cashier_test', 'cashier@test.invalid', 'Password!928', Role.CASHIER
        )
        self.member_user = User.objects.create_user(
            'repayment_member', 'member@test.invalid', 'Password!928', Role.MEMBER
        )
        self.member = Member.objects.create(
            user=self.member_user,
            employee_id='DTU-REPAY-1',
            full_name='Repayment Member',
            national_id='NAT-REPAY-1',
            gender=Member.Gender.MALE,
            marital_status=Member.MaritalStatus.SINGLE,
            phone_number='0912000000',
            department='IT',
            job_title='Lecturer',
            gross_salary=Decimal('10000.00'),
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )

    def _loan_with_schedule(self, sequence):
        loan = LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('300.00'),
            tenor_months=12,
            status=LoanApplication.Status.DISBURSED,
            queue_sequence=sequence,
        )
        for number, principal, installment in (
            (1, '100.00', '110.00'),
            (2, '200.00', '205.00'),
        ):
            RepaymentSchedule.objects.create(
                loan=loan,
                installment_no=number,
                due_date='2026-01-01',
                amount_due=Decimal(installment),
                principal_component=Decimal(principal),
                interest_component=Decimal(installment) - Decimal(principal),
            )
        return loan

    def test_installments_settle_loan_after_last_row(self):
        loan = self._loan_with_schedule(901)

        first = record_installment_payment(loan, user=self.actor)
        self.assertEqual(first.installment_no, 1)
        loan.refresh_from_db()
        self.assertEqual(loan.status, LoanApplication.Status.DISBURSED)

        last = record_installment_payment(loan, user=self.actor)
        self.assertEqual(last.installment_no, 2)
        loan.refresh_from_db()
        self.assertEqual(loan.status, LoanApplication.Status.SETTLED)
        self.assertFalse(RepaymentSchedule.objects.filter(loan=loan, paid=False).exists())
        self.assertTrue(AuditLog.objects.filter(action='LOAN_SETTLED').exists())

    def test_early_settlement_marks_rows_paid_and_returns_principal_only(self):
        loan = self._loan_with_schedule(902)
        RepaymentSchedule.objects.filter(loan=loan, installment_no=1).update(paid=True)

        amount = settle_loan_early(loan, self.actor)

        self.assertEqual(amount, Decimal('200.00'))
        loan.refresh_from_db()
        self.assertEqual(loan.status, LoanApplication.Status.SETTLED)
        self.assertFalse(RepaymentSchedule.objects.filter(loan=loan, paid=False).exists())
        self.assertTrue(AuditLog.objects.filter(action='LOAN_EARLY_SETTLED').exists())
