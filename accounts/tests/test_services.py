from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.models import Role, User
from accounts.services import register_member
from accounts.views import RegisterView
from core.models import Member


class MemberRegistrationTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            'registration_manager',
            'registration-manager@test.invalid',
            'Password!928',
            Role.MANAGER,
        )
        self.client.force_login(self.manager)

    def _registration_data(self):
        return {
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
        }

    def test_manager_registration_creates_active_member(self):
        response = self.client.post(reverse('accounts:register'), {
            **self._registration_data(),
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('manager:dashboard'))
        user = User.objects.get(username='new_dtu_member')
        member = user.member_profile
        self.assertEqual(user.role, Role.MEMBER)
        self.assertTrue(user.check_password('ExcellentPassword!482'))
        self.assertEqual(member.status, Member.Status.ACTIVE)
        self.assertTrue(
            Member.objects.filter(pk=member.pk, status=Member.Status.ACTIVE).exists()
        )

    def test_non_manager_cannot_create_member(self):
        non_manager = User.objects.create_user(
            'registration_member', 'registration-member@test.invalid',
            'Password!928', Role.MEMBER,
        )
        request = RequestFactory().post(
            reverse('accounts:register'),
            self._registration_data(),
        )
        request.user = non_manager

        with self.assertRaises(PermissionDenied):
            RegisterView.as_view()(request)
        self.assertFalse(User.objects.filter(username='new_dtu_member').exists())

    def test_anonymous_registration_is_redirected_to_login(self):
        request = RequestFactory().get(reverse('accounts:register'))
        request.user = AnonymousUser()
        response = RegisterView.as_view()(request)

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response['Location'])

    def test_non_permanent_employee_is_rejected_by_service(self):
        with self.assertRaisesMessage(ValidationError, 'BR1'):
            register_member({'is_permanent_employee': False})

        self.assertFalse(User.objects.filter(username='new_dtu_member').exists())
