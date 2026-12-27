# savings/tests/test_services.py
from django.test import TestCase
from decimal import Decimal
from django.core.exceptions import ValidationError

from accounts.models import Role, User
from core.models import Member, SystemConfiguration
from loans.models import LoanApplication
from savings.models import SavingsAccount, SavingsTransaction
from savings.services import (
    apply_payroll_deduction,
    credit_voluntary_interest_for_active_members,
    record_missed_compulsory_deposit,
)


class VoluntaryInterestCreditTests(TestCase):
    def test_active_members_receive_configured_interest(self):
        actor = User.objects.create_user(
            'accountant_test', 'accountant@test.invalid', 'Password!928', Role.ACCOUNTANT
        )
        member_user = User.objects.create_user(
            'interest_member', 'interest@test.invalid', 'Password!928', Role.MEMBER
        )
        member = Member.objects.create(
            user=member_user,
            employee_id='DTU-INTEREST-1',
            full_name='Interest Member',
            national_id='NAT-INTEREST-1',
            gender=Member.Gender.FEMALE,
            marital_status=Member.MaritalStatus.SINGLE,
            phone_number='0912000001',
            department='IT',
            job_title='Lecturer',
            gross_salary=Decimal('12000.00'),
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )
        SystemConfiguration.objects.create(
            key='voluntary_savings_interest_rate',
            value='7.00',
            updated_by=actor,
        )
        SavingsAccount.objects.create(member=member, voluntary_balance=Decimal('1000.00'))

        credited = credit_voluntary_interest_for_active_members(actor)

        account = SavingsAccount.objects.get(member=member)
        transaction = SavingsTransaction.objects.get(
            account=account, txn_type=SavingsTransaction.TxnType.INTEREST_CREDIT
        )
        self.assertEqual(credited, 1)
        self.assertEqual(account.voluntary_balance, Decimal('1070.00'))
        self.assertEqual(transaction.amount, Decimal('70.00'))


class CompulsoryDepositTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_user(
            'deposit_accountant', 'deposit-accountant@test.invalid',
            'Password!928', Role.ACCOUNTANT,
        )
        self.member_user = User.objects.create_user(
            'deposit_member', 'deposit-member@test.invalid', 'Password!928', Role.MEMBER,
        )
        self.member = Member.objects.create(
            user=self.member_user,
            employee_id='DTU-DEPOSIT-1',
            full_name='Deposit Member',
            national_id='NAT-DEPOSIT-1',
            gender=Member.Gender.MALE,
            marital_status=Member.MaritalStatus.SINGLE,
            phone_number='0912000002',
            department='IT',
            job_title='Lecturer',
            gross_salary=Decimal('10000.00'),
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )

    def test_payroll_deduction_below_minimum_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, 'below the required 10%'):
            apply_payroll_deduction(self.member, '999.99', '2026-12', self.actor)
        self.assertFalse(SavingsTransaction.objects.exists())

    def test_missed_deposit_is_split_when_no_active_loan_exists(self):
        record_missed_compulsory_deposit(
            self.member, '1000.00', '2026-11', self.actor,
        )

        account = SavingsAccount.objects.get(member=self.member)
        self.assertEqual(account.compulsory_balance, Decimal('700.00'))
        self.assertEqual(account.share_capital_balance, Decimal('300.00'))

    def test_missed_deposit_is_blocked_by_active_loan_application(self):
        LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('100.00'),
            tenor_months=12,
            queue_sequence=9876,
        )

        with self.assertRaisesMessage(ValidationError, 'active loan or loan application'):
            record_missed_compulsory_deposit(
                self.member, '1000.00', '2026-11', self.actor,
            )
        self.assertFalse(SavingsTransaction.objects.exists())
