from decimal import Decimal

from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.models import Role, User
from core.models import Member
from governance.models import GovernanceRecord
from loans.models import LoanApplication
from portals.manager.views import GovernanceRecordsView, ManagerDashboardView


class ManagerPortalLoanAndBackupTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            'dashboard_manager', 'dashboard-manager@test.invalid',
            'Password!928', Role.MANAGER,
        )
        member_user = User.objects.create_user(
            'dashboard_member', 'dashboard-member@test.invalid',
            'Password!928', Role.MEMBER,
        )
        self.member = Member.objects.create(
            user=member_user,
            employee_id='DTU-DASHBOARD-1',
            full_name='Dashboard Member',
            national_id='NAT-DASHBOARD-1',
            gender=Member.Gender.MALE,
            marital_status=Member.MaritalStatus.SINGLE,
            phone_number='0912000004',
            department='IT',
            job_title='Lecturer',
            gross_salary=Decimal('10000.00'),
            date_joined_cooperative='2020-01-01',
            status=Member.Status.ACTIVE,
            is_permanent_employee=True,
        )
        self.application = LoanApplication.objects.create(
            member=self.member,
            requested_amount=Decimal('100.00'),
            tenor_months=12,
            status=LoanApplication.Status.COMMITTEE_APPROVED,
            queue_sequence=9910,
        )
        self.client.force_login(self.manager)

    def test_dashboard_lists_loans_waiting_for_manager_signoff(self):
        request = RequestFactory().get(reverse('manager:dashboard'))
        request.user = self.manager
        response = ManagerDashboardView.as_view()(request)

        applications = response.context_data['loans_pending_signoff']
        self.assertEqual(list(applications), [self.application])

    def test_manager_can_approve_committee_approved_application(self):
        response = self.client.post(
            reverse('manager:decide_loan', args=[self.application.pk]),
            {'decision': 'APPROVED', 'reason': 'Final sign-off'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('manager:dashboard'))
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, LoanApplication.Status.APPROVED)

    def test_manager_can_download_database_backup(self):
        response = self.client.get(reverse('manager:db_backup'))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment;'))
        self.assertIn('db.sqlite3', response['Content-Disposition'])

    def test_manager_can_create_and_view_governance_records(self):
        response = self.client.post(
            reverse('manager:governance_records'),
            {
                'title': 'Quarterly committee meeting',
                'meeting_date': '2026-12-20',
                'resolution_type': GovernanceRecord.ResolutionType.COMMITTEE_MINUTE,
                'summary': 'Reviewed the quarterly financial report.',
            },
        )

        self.assertEqual(response.status_code, 302)
        record = GovernanceRecord.objects.get()
        self.assertEqual(record.recorded_by, self.manager)

        request = RequestFactory().get(reverse('manager:governance_records'))
        request.user = self.manager
        page = GovernanceRecordsView.as_view()(request)
        self.assertEqual(list(page.context_data['records']), [record])
