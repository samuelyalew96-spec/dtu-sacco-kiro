# notifications/tests/test_services.py
from django.test import TestCase
from django.test import override_settings

from accounts.models import Role, User
from core.models import Member
from notifications.models import NotificationLog
from notifications.services import send_sms_alert


class SendSmsAlertTests(TestCase):
    @override_settings(SMS_GATEWAY_URL='', DEBUG=True)
    def test_send_sms_alert_creates_notification_log(self):
        user = User.objects.create_user(
            'sms_member', 'sms_member@test.invalid', 'Password!928', Role.MEMBER,
        )
        member = Member.objects.create(
            user=user,
            employee_id='SMS-1',
            full_name='SMS Member',
            national_id='NAT-SMS-1',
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

        log = send_sms_alert(member, 'TEST_EVENT', 'Test notification')

        self.assertEqual(NotificationLog.objects.count(), 1)
        self.assertEqual(log.recipient_member, member)
        self.assertEqual(log.phone_number, member.phone_number)
        self.assertEqual(log.event_type, 'TEST_EVENT')
        self.assertEqual(log.message, 'Test notification')
        self.assertEqual(log.status, NotificationLog.Status.SENT)
