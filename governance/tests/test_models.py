# governance/tests/test_models.py
from django.test import TestCase

from accounts.models import Role, User
from governance.models import GovernanceRecord


class GovernanceRecordTests(TestCase):
    def test_governance_record_stores_resolution_metadata(self):
        manager = User.objects.create_user(
            'governance_manager',
            'governance-manager@test.invalid',
            'Password!928',
            Role.MANAGER,
        )

        record = GovernanceRecord.objects.create(
            title='Annual budget resolution',
            meeting_date='2026-12-20',
            resolution_type=GovernanceRecord.ResolutionType.GENERAL_ASSEMBLY_RESOLUTION,
            summary='Approved the annual budget.',
            recorded_by=manager,
        )

        self.assertEqual(record.recorded_by, manager)
        self.assertEqual(
            record.get_resolution_type_display(),
            'General Assembly Resolution',
        )
