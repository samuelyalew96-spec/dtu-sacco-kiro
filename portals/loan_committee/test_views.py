from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role, User
from core.models import Member
from loans.models import LoanApplication, RepaymentSchedule


class DisbursedLoanActionsTests(TestCase):
    def setUp(self):
        self.committee_user = User.objects.create_user(
            'committee_test', 'committee@test.invalid', 'Password!928', Role.LOAN_COMMITTEE,
        )
        self.member = self._create_member('COMMITTEE-LOAN-1')
        self.guarantor = self._create_member('COMMITTEE-LOAN-2')
        self.loan = LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('300.00'),
            tenor_months=12,
            guarantor=self.guarantor,
            status=LoanApplication.Status.DISBURSED,
            queue_sequence=9801,
        )
        self.client.force_login(self.committee_user)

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
            gross_salary=Decimal('10000.00'),
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )

    def test_grace_action_updates_disbursed_loan(self):
        until_date = timezone.localdate() + timedelta(days=5)

        response = self.client.post(
            reverse('committee:grace', args=[self.loan.pk]),
            {'until_date': until_date.isoformat()},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('committee:disbursed'))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.grace_period_until, until_date)

    def test_default_action_marks_loan_defaulted(self):
        response = self.client.post(reverse('committee:default', args=[self.loan.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('committee:disbursed'))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.status, LoanApplication.Status.DEFAULTED)

    def test_overdue_action_applies_penalty(self):
        installment = RepaymentSchedule.objects.create(
            loan=self.loan,
            installment_no=1,
            due_date=timezone.localdate() - timedelta(days=1),
            amount_due=Decimal('110.00'),
            principal_component=Decimal('100.00'),
            interest_component=Decimal('10.00'),
        )

        response = self.client.post(reverse('committee:overdue'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('committee:disbursed'))
        installment.refresh_from_db()
        self.assertEqual(installment.penalty_amount, Decimal('2.00'))
