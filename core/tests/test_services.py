# core/tests/test_services.py
from decimal import Decimal

from django.test import TestCase

from accounts.models import Role, User
from core.models import Member
from core.services import process_member_exit
from django.core.exceptions import ValidationError
from loans.models import LoanApplication, RepaymentSchedule
from savings.models import SavingsAccount, SavingsTransaction


class ProcessMemberExitTests(TestCase):
    def setUp(self):
        self.member = self._create_member('EXIT-1')
        self.other_member = self._create_member('EXIT-2')

    def _create_member(self, employee_id):
        user = User.objects.create_user(
            employee_id.lower(), f'{employee_id.lower()}@test.invalid',
            'Password!928', Role.MEMBER,
        )
        return Member.objects.create(
            user=user,
            employee_id=employee_id,
            full_name=f'Member {employee_id}',
            national_id=f'NAT-{employee_id}',
            gender=Member.Gender.MALE,
            marital_status=Member.MaritalStatus.SINGLE,
            phone_number='0912000000',
            department='IT',
            job_title='Lecturer',
            gross_salary='10000.00',
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )

    def _active_loan(self, member, guarantor, sequence):
        return LoanApplication.objects.create(
            member=member,
            requested_amount='100.00',
            tenor_months=12,
            guarantor=guarantor,
            status=LoanApplication.Status.DISBURSED,
            queue_sequence=sequence,
        )

    def test_exit_is_blocked_by_queued_application(self):
        loan = self._active_loan(self.member, self.other_member, 9901)
        LoanApplication.objects.filter(pk=loan.pk).update(
            status=LoanApplication.Status.QUEUED,
        )

        with self.assertRaisesMessage(ValidationError, 'un-disbursed loan application'):
            process_member_exit(self.member, 'Leaving employment', self.member.user)

        self.member.refresh_from_db()
        self.assertEqual(self.member.status, Member.Status.ACTIVE)

    def test_exit_is_blocked_while_member_guarantees_active_loan(self):
        self._active_loan(self.other_member, self.member, 9902)

        with self.assertRaisesMessage(ValidationError, 'guaranteeing an active loan'):
            process_member_exit(self.member, 'Leaving employment', self.member.user)

        self.member.refresh_from_db()
        self.assertEqual(self.member.status, Member.Status.ACTIVE)

    def test_exit_is_blocked_by_committee_approved_application(self):
        LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('100.00'),
            tenor_months=12,
            status=LoanApplication.Status.COMMITTEE_APPROVED,
            queue_sequence=9903,
        )

        with self.assertRaisesMessage(ValidationError, 'un-disbursed loan application'):
            process_member_exit(self.member, 'Leaving employment', self.member.user)

    def _disbursed_loan(self, sequence):
        loan = self._active_loan(self.member, self.other_member, sequence)
        RepaymentSchedule.objects.create(
            loan=loan,
            installment_no=1,
            due_date='2026-12-01',
            amount_due=Decimal('110.00'),
            principal_component=Decimal('100.00'),
            interest_component=Decimal('10.00'),
        )
        return loan

    def test_exit_settles_loan_from_member_savings_in_category_order(self):
        loan = self._disbursed_loan(9904)
        account = SavingsAccount.objects.create(
            member=self.member,
            voluntary_balance=Decimal('40.00'),
            compulsory_balance=Decimal('30.00'),
            share_capital_balance=Decimal('50.00'),
        )

        process_member_exit(self.member, 'Retirement', self.member.user)

        account.refresh_from_db()
        loan.refresh_from_db()
        self.member.refresh_from_db()
        self.assertEqual(self.member.status, Member.Status.EXITED)
        self.assertEqual(loan.status, LoanApplication.Status.SETTLED)
        self.assertEqual(account.voluntary_balance, Decimal('0.00'))
        self.assertEqual(account.compulsory_balance, Decimal('0.00'))
        self.assertEqual(account.share_capital_balance, Decimal('20.00'))
        self.assertEqual(
            list(SavingsTransaction.objects.filter(account=account).order_by('pk').values_list(
                'balance_category', 'amount',
            )),
            [
                (SavingsTransaction.Category.VOLUNTARY, Decimal('40.00')),
                (SavingsTransaction.Category.COMPULSORY, Decimal('30.00')),
                (SavingsTransaction.Category.SHARE, Decimal('30.00')),
            ],
        )
        self.assertFalse(loan.schedule.filter(paid=False).exists())

    def test_exit_recovers_uncovered_principal_from_guarantor(self):
        loan = self._disbursed_loan(9905)
        borrower_account = SavingsAccount.objects.create(
            member=self.member, voluntary_balance=Decimal('40.00'),
        )
        guarantor_account = SavingsAccount.objects.create(
            member=self.other_member, voluntary_balance=Decimal('80.00'),
        )

        process_member_exit(self.member, 'Death', self.member.user)

        borrower_account.refresh_from_db()
        guarantor_account.refresh_from_db()
        loan.refresh_from_db()
        self.member.refresh_from_db()
        self.assertEqual(self.member.status, Member.Status.EXITED)
        self.assertEqual(loan.status, LoanApplication.Status.DEFAULTED)
        self.assertEqual(borrower_account.voluntary_balance, Decimal('0.00'))
        self.assertEqual(guarantor_account.voluntary_balance, Decimal('20.00'))
        self.assertEqual(
            SavingsTransaction.objects.filter(account=guarantor_account).get().amount,
            Decimal('60.00'),
        )
