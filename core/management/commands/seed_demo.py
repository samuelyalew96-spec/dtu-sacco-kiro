from datetime import date
from decimal import Decimal
from django.core.management.base import BaseCommand
from accounts.models import Role, User
from core.models import Member, SystemConfiguration
from core.services import approve_member_registration

class Command(BaseCommand):
    help = "Seeds initial system configuration and 5 demo portal users"

    def handle(self, *args, **options):
        mgr, _ = User.objects.get_or_create(
            username="smoke_manager",
            defaults={"email": "manager@dtu.edu.et", "role": Role.MANAGER},
        )
        mgr.set_password("123456")
        mgr.save()

        configs = [
            ("loan_ceiling", "300000.00"),
            ("dividend_distribution_enabled", "True"),
            ("loan_interest_rate", "10.00"),
            ("voluntary_savings_interest_rate", "7.00"),
            ("loan_multiplier", "6"),
            ("min_membership_months", "6"),
            ("min_tenor_months", "12"),
            ("max_tenor_months", "60"),
            ("max_postpone_months", "12"),
            ("compulsory_ratio", "0.70"),
            ("share_ratio", "0.30"),
        ]
        for key, val in configs:
            config, created = SystemConfiguration.objects.get_or_create(
                key=key, defaults={"value": val, "updated_by": mgr}
            )
            # Repair the legacy seeder value without overwriting later Manager edits.
            if key == "loan_interest_rate" and not created and config.value == "0.08":
                config.value = val
                config.updated_by = mgr
                config.save()

        staff = [
            ("smoke_accountant", "accountant@dtu.edu.et", Role.ACCOUNTANT),
            ("smoke_cashier", "cashier@dtu.edu.et", Role.CASHIER),
            ("smoke_loan_committee", "committee@dtu.edu.et", Role.LOAN_COMMITTEE),
        ]
        for uname, email, role in staff:
            u, _ = User.objects.get_or_create(
                username=uname, defaults={"email": email, "role": role}
            )
            u.set_password("123456")
            u.save()

        mem_user, _ = User.objects.get_or_create(
            username="smoke_loan_applicant",
            defaults={"email": "member@dtu.edu.et", "role": Role.MEMBER},
        )
        mem_user.set_password("123456")
        mem_user.save()

        if not Member.objects.filter(user=mem_user).exists():
            m = Member.objects.create(
                user=mem_user,
                employee_id="DTU-0101",
                full_name="Abebe Kebede",
                national_id="NAT-0101",
                gender=Member.Gender.MALE,
                marital_status=Member.MaritalStatus.SINGLE,
                phone_number="0912000101",
                department="IT",
                job_title="Lecturer",
                gross_salary=Decimal("10000.00"),
                date_joined_cooperative=date(2025, 1, 1),
                status=Member.Status.INACTIVE,
                is_permanent_employee=True,
            )
            approve_member_registration(m, mgr)

        self.stdout.write(self.style.SUCCESS("DTU SACCO 5 role portals ready!"))
