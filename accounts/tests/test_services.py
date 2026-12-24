from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User
from core.models import Member


class MemberRegistrationTests(TestCase):
    def test_registration_creates_inactive_member_pending_approval(self):
        response = self.client.post(reverse('accounts:register'), {
            'username': 'new_dtu_member',
            'email': 'new.member@dtu.edu.et',
            'password': 'ExcellentPassword!482',
            'employee_id': 'DTU-9090',
            'full_name': 'New DTU Member',
            'national_id': 'NAT-9090',
            'gender': Member.Gender.FEMALE,
            'marital_status': Member.MaritalStatus.SINGLE,
            'phone_number': '0912909090',
            'department': 'Engineering',
            'job_title': 'Lecturer',
            'gross_salary': '18000.00',
            'date_joined_cooperative': '2025-01-15',
            'is_permanent_employee': 'on',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('accounts:login'))
        user = User.objects.get(username='new_dtu_member')
        member = user.member_profile
        self.assertEqual(user.role, Role.MEMBER)
        self.assertTrue(user.check_password('ExcellentPassword!482'))
        self.assertEqual(member.status, Member.Status.INACTIVE)
        self.assertTrue(
            Member.objects.filter(pk=member.pk, status=Member.Status.INACTIVE).exists()
        )
