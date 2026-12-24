# savings/tests/test_services.py
from django.test import TestCase
from decimal import Decimal

from accounts.models import Role, User
from core.models import Member, SystemConfiguration
from savings.models import SavingsAccount, SavingsTransaction
from savings.services import credit_voluntary_interest_for_active_members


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
