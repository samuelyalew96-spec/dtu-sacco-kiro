from unittest.mock import call, patch

from django.core.management import call_command
from django.test import SimpleTestCase


class SetupProjectCommandTests(SimpleTestCase):
    @patch('core.management.commands.setup_project.call_command')
    def test_runs_migrations_before_demo_seed(self, mocked_call_command):
        call_command('setup_project', verbosity=0)

        self.assertEqual(
            mocked_call_command.call_args_list,
            [
                call('migrate', interactive=False, verbosity=0),
                call('seed_demo', verbosity=0),
            ],
        )
