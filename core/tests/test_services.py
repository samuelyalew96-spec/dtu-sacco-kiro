# core/tests/test_services.py
from django.test import TestCase

from accounts.models import Role, User
from core.models import Member
from core.services import process_member_exit
from django.core.exceptions import ValidationError
from loans.models import LoanApplication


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

    def test_exit_is_blocked_by_member_active_loan(self):
        self._active_loan(self.member, self.other_member, 9901)

        with self.assertRaisesMessage(ValidationError, 'active loan or application'):
            process_member_exit(self.member, 'Leaving employment', self.member.user)

        self.member.refresh_from_db()
        self.assertEqual(self.member.status, Member.Status.ACTIVE)

    def test_exit_is_blocked_while_member_guarantees_active_loan(self):
        self._active_loan(self.other_member, self.member, 9902)

        with self.assertRaisesMessage(ValidationError, 'guaranteeing an active loan'):
            process_member_exit(self.member, 'Leaving employment', self.member.user)

        self.member.refresh_from_db()
        self.assertEqual(self.member.status, Member.Status.ACTIVE)
