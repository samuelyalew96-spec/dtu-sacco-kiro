# loans/tests/test_services.py
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Role, User
from core.models import AuditLog, Member
from loans.models import LoanApplication, RepaymentSchedule
from loans.services import (
    decide_application,
    postpone_application,
    record_installment_payment,
    recover_default_from_guarantor,
    settle_loan_early,
)
from savings.models import SavingsAccount, SavingsTransaction


class LoanRepaymentTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_user(
            'cashier_test', 'cashier@test.invalid', 'Password!928', Role.CASHIER
        )
        self.committee = User.objects.create_user(
            'repayment_committee', 'repayment-committee@test.invalid',
            'Password!928', Role.LOAN_COMMITTEE,
        )
        self.manager = User.objects.create_user(
            'repayment_manager', 'repayment-manager@test.invalid',
            'Password!928', Role.MANAGER,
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

    def test_committee_approval_requires_manager_signoff_before_approval(self):
        application = LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('100.00'),
            tenor_months=12,
            queue_sequence=903,
        )

        decide_application(application, 'APPROVED', 'committee review', self.committee)
        application.refresh_from_db()
        self.assertEqual(
            application.status, LoanApplication.Status.COMMITTEE_APPROVED,
        )

        decide_application(application, 'APPROVED', 'final review', self.manager)
        application.refresh_from_db()
        self.assertEqual(application.status, LoanApplication.Status.APPROVED)

    def test_application_cannot_be_postponed_twice(self):
        application = LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('100.00'),
            tenor_months=12,
            queue_sequence=904,
        )
        postpone_application(application, 3, self.committee)
        LoanApplication.objects.filter(pk=application.pk).update(
            status=LoanApplication.Status.QUEUED,
        )
        application.refresh_from_db()

        with self.assertRaisesMessage(
            ValidationError, 'BR12: A loan application may only be postponed once.'
        ):
            postpone_application(application, 3, self.committee)

    def test_installment_audit_includes_penalty_in_total_collected(self):
        loan = self._loan_with_schedule(905)
        installment = loan.schedule.get(installment_no=1)
        installment.penalty_amount = Decimal('5.00')
        installment.save(update_fields=['penalty_amount'])

        record_installment_payment(loan, installment.pk, self.actor)

        audit = AuditLog.objects.get(
            action='LOAN_INSTALLMENT_PAID', object_id=str(installment.pk),
        )
        self.assertEqual(audit.new_value['total_collected'], '115.00')
        self.assertEqual(audit.new_value['penalty_amount'], '5.00')

    def test_default_recovery_debits_guarantor_balances_in_order(self):
        guarantor_user = User.objects.create_user(
            'repayment_guarantor', 'repayment-guarantor@test.invalid',
            'Password!928', Role.MEMBER,
        )
        guarantor = Member.objects.create(
            user=guarantor_user,
            employee_id='DTU-REPAY-GUARANTOR',
            full_name='Repayment Guarantor',
            national_id='NAT-REPAY-GUARANTOR',
            gender=Member.Gender.FEMALE,
            marital_status=Member.MaritalStatus.SINGLE,
            phone_number='0912000003',
            department='IT',
            job_title='Lecturer',
            gross_salary=Decimal('10000.00'),
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )
        loan = self._loan_with_schedule(906)
        loan.guarantor = guarantor
        loan.save(update_fields=['guarantor'])
        account = SavingsAccount.objects.create(
            member=guarantor,
            voluntary_balance=Decimal('50.00'),
            compulsory_balance=Decimal('75.00'),
            share_capital_balance=Decimal('200.00'),
        )

        recover_default_from_guarantor(loan, self.actor)

        account.refresh_from_db()
        loan.refresh_from_db()
        self.assertEqual(loan.status, LoanApplication.Status.DEFAULTED)
        self.assertEqual(account.voluntary_balance, Decimal('0.00'))
        self.assertEqual(account.compulsory_balance, Decimal('0.00'))
        self.assertEqual(account.share_capital_balance, Decimal('25.00'))
        self.assertEqual(
            list(SavingsTransaction.objects.filter(account=account).order_by('pk').values_list(
                'balance_category', 'amount',
            )),
            [
                (SavingsTransaction.Category.VOLUNTARY, Decimal('50.00')),
                (SavingsTransaction.Category.COMPULSORY, Decimal('75.00')),
                (SavingsTransaction.Category.SHARE, Decimal('175.00')),
            ],
        )
        self.assertFalse(loan.schedule.filter(paid=False).exists())
