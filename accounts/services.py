# accounts/services.py
# Business-rule logic for the accounts app lives here, not in views or models.

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from accounts.models import Role, User


def register_member(data):
    """Create an active member account for a permanent DTU employee."""
    from core.models import Member

    if not data.get('is_permanent_employee'):
        raise ValidationError(
            'BR1: Only permanent DTU employees may be activated as members.'
        )
    validate_password(data['password'])

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=data['username'],
                email=data['email'],
                password=data['password'],
                role=Role.MEMBER,
            )
            member = Member.objects.create(
                user=user,
                employee_id=data['employee_id'],
                full_name=data['full_name'],
                national_id=data['national_id'],
                gender=data['gender'],
                marital_status=data['marital_status'],
                phone_number=data['phone_number'],
                department=data['department'],
                job_title=data['job_title'],
                gross_salary=data['gross_salary'],
                date_joined_cooperative=data['date_joined_cooperative'],
                is_permanent_employee=data['is_permanent_employee'],
                status=Member.Status.ACTIVE,
            )
    except IntegrityError as exc:
        raise ValidationError(
            'A user with this username or email, employee ID, or national ID already exists.'
        ) from exc
    return member
