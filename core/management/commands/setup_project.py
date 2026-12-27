from django.core.management import BaseCommand, call_command


class Command(BaseCommand):
    help = 'Apply database migrations and seed the demo users and configuration.'

    def handle(self, *args, **options):
        verbosity = options.get('verbosity', 1)
        call_command('migrate', interactive=False, verbosity=verbosity)
        call_command('seed_demo', verbosity=verbosity)
        self.stdout.write(
            self.style.SUCCESS('Project setup complete.')
        )
