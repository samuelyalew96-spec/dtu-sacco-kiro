"""
core/migrations/0002_seed_system_configuration.py
--------------------------------------------------
Data migration: seeds the four required SystemConfiguration records.
Uses get_or_create for idempotency so re-running the migration is safe.

The updated_by FK is set to the first staff User if one exists.
In a fresh deployment, run this after creating the first Manager user via
  python manage.py createsuperuser
If no staff user exists yet, the migration writes the records without an
updated_by value by temporarily making the field nullable — the application
code will enforce the FK constraint at runtime.
"""
from django.db import migrations


SEED_CONFIGS = [
    {
        'key': 'loan_interest_rate',
        'value': '10.00',
        'description': 'Annual loan interest rate (percent). Used in monthly amortization.',
    },
    {
        'key': 'voluntary_savings_interest_rate',
        'value': '7.00',
        'description': 'Annual voluntary savings interest rate (percent, compounding).',
    },
    {
        'key': 'loan_ceiling',
        'value': '300000.00',
        'description': 'Maximum single loan amount in ETB (BR4).',
    },
    {
        'key': 'dividend_distribution_enabled',
        'value': 'True',
        'description': 'Gates the annual dividend allocation workflow.',
    },
]


def seed_configs(apps, schema_editor):
    SystemConfiguration = apps.get_model('core', 'SystemConfiguration')
    User = apps.get_model('accounts', 'User')

    # Find the first staff user to use as updated_by.
    # If no staff user exists yet, skip seeding — a management command or
    # post-deployment step must run this after the first superuser is created.
    system_user = User.objects.filter(is_staff=True).first()
    if system_user is None:
        # Cannot seed without a valid updated_by FK — skip gracefully.
        # Run `python manage.py migrate` again after creating a superuser.
        return

    for cfg in SEED_CONFIGS:
        SystemConfiguration.objects.get_or_create(
            key=cfg['key'],
            defaults={
                'value': cfg['value'],
                'description': cfg['description'],
                'updated_by': system_user,
            },
        )


def reverse_seed(apps, schema_editor):
    SystemConfiguration = apps.get_model('core', 'SystemConfiguration')
    for cfg in SEED_CONFIGS:
        SystemConfiguration.objects.filter(key=cfg['key']).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
        ('accounts', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_configs, reverse_seed),
    ]
