"""
Standalone smoke runner for the Manager portal + role redirect.
Usage: python smoke_portals.py
"""
import os
import sys
from datetime import date
from decimal import Decimal

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dtu_sacco.settings.development')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
django.setup()

from django.conf import settings  # noqa: E402
from django.test import Client  # noqa: E402
from django.urls import reverse  # noqa: E402

from accounts.models import Role, User  # noqa: E402
from core.models import Member, SystemConfiguration  # noqa: E402
from core.services import (  # noqa: E402
    approve_member_registration,
    reject_member_registration,
    update_system_configuration,
)

settings.ALLOWED_HOSTS.append('testserver')  # Django test client default host


def make_member(username, employee_suffix, national_suffix, permanent, married=False):
    user = User.objects.filter(username=username).first()
    if user is None:
        user = User.objects.create_user(
            username=username, email=username + '@example.com',
            password='Passw0rd!', role=Role.MEMBER,
        )
    Member.objects.filter(user=user).delete()
    return Member.objects.create(
        user=user,
        employee_id='SMOKE-EMP-' + employee_suffix,
        full_name='Smoke ' + employee_suffix,
        national_id='SMOKE-NAT-' + national_suffix,
        gender=Member.Gender.MALE,
        marital_status=(Member.MaritalStatus.MARRIED if married else Member.MaritalStatus.SINGLE),
        phone_number='09110000' + national_suffix[-2:],
        department='IT', job_title='Officer',
        gross_salary=Decimal('10000.00'),
        date_joined_cooperative=date(2026, 6, 1),
        status=Member.Status.INACTIVE,
        is_permanent_employee=permanent,
    )


def main():
    ok = True

    print('--- ensure role users ---')
    users = {}
    for role in Role.values:
        username = 'smoke_' + role.lower()
        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username=username, email=username + '@example.com',
                password='Passw0rd!', role=role,
            )
        users[role] = user
    print('users ready for', sorted(users))

    print('--- anonymous behaviour ---')
    c = Client()
    r = c.get('/')
    print('GET / (anon)                      ->', r.status_code, r.get('Location', ''))
    r = c.get(reverse('accounts:portal'))
    print('GET /accounts/portal/ (anon)      ->', r.status_code, r.get('Location', ''))
    ok &= r.status_code == 302 and '/accounts/login/' in (r.get('Location') or '')

    print('--- role redirect mapping ---')
    expected = {
        Role.MANAGER: '/manager/dashboard/',
        Role.ACCOUNTANT: '/accountant/dashboard/',
        Role.CASHIER: '/cashier/dashboard/',
        Role.LOAN_COMMITTEE: '/committee/dashboard/',
        Role.MEMBER: '/member/dashboard/',
    }
    for role, target in expected.items():
        c = Client()
        c.force_login(users[role])
        r = c.get(reverse('accounts:portal'))
        loc = r.get('Location', '')
        print(f'{role:14s} -> {r.status_code} {loc} (expected {target})')
        ok &= r.status_code == 302 and loc == target

    print('--- manager pages render ---')
    c = Client()
    c.force_login(users[Role.MANAGER])
    for name in ('manager:dashboard', 'manager:pending_members',
                 'manager:system_config', 'manager:audit_log'):
        r = c.get(reverse(name))
        print(f'GET {name:28s} -> {r.status_code}')
        ok &= r.status_code == 200

    print('--- rbac: wrong role blocked ---')
    c = Client()
    c.force_login(users[Role.CASHIER])
    for name in ('manager:dashboard', 'manager:pending_members',
                 'manager:audit_log', 'manager:system_config'):
        r = c.get(reverse(name))
        print(f'cashier GET {name:28s} -> {r.status_code}')
        ok &= r.status_code == 403

    print('--- member registration flows (service level) ---')
    mgr = users[Role.MANAGER]
    permanent = make_member('smoke_perm_member', '001', '001', True)
    m = approve_member_registration(permanent, mgr)
    print('permanent member activation allowed:', m.status == Member.Status.ACTIVE)
    ok &= m.status == Member.Status.ACTIVE

    nonperm = make_member('smoke_nonperm_member', '002', '002', False)
    try:
        approve_member_registration(nonperm, mgr)
        print('BR1 enforcement: FAIL (activation allowed)')
        ok = False
    except Exception as exc:  # ValidationError expected
        print('BR1 enforcement blocked with:', type(exc).__name__)
        ok &= type(exc).__name__ == 'ValidationError'

    rejected = reject_member_registration(nonperm, mgr, reason='Not a permanent employee')
    print('reject sets EXITED:', rejected.status == Member.Status.EXITED)
    ok &= rejected.status == Member.Status.EXITED

    print('--- system configuration validation ---')
    try:
        update_system_configuration('loan_ceiling', '-1', mgr)
        print('ceiling bound: FAIL (negative accepted)')
        ok = False
    except Exception as exc:
        print('ceiling bound blocked with:', type(exc).__name__)
        ok &= type(exc).__name__ == 'ValidationError'
    cfg = update_system_configuration('loan_ceiling', '350000.00', mgr)
    print('ceiling update applied:', cfg.value == '350000.00')
    ok &= cfg.value == '350000.00'
    update_system_configuration('loan_ceiling', '300000.00', mgr)
    cfg.refresh_from_db()
    print('ceiling restored:', cfg.value == '300000.00')
    ok &= cfg.value == '300000.00'

    print('--- approve/reject over HTTP (manager view, CSRF ok) ---')
    http_member = make_member('smoke_http_member', '003', '003', True, married=True)
    c = Client()
    c.force_login(mgr)
    r = c.post(reverse('manager:approve_member', args=[http_member.pk]))
    print('HTTP approve ->', r.status_code, r.get('Location', ''))
    http_member.refresh_from_db()
    print('HTTP approve sets ACTIVE:', http_member.status == Member.Status.ACTIVE)
    ok &= r.status_code == 302 and http_member.status == Member.Status.ACTIVE

    r = c.post(reverse('manager:reject_member', args=[http_member.pk]), {'reason': 'smoke'})
    print('HTTP reject of ACTIVE member ->', r.status_code, r.get('Location', ''))
    http_member.refresh_from_db()
    print('ACTIVE member stayed ACTIVE after reject attempt:',
          http_member.status == Member.Status.ACTIVE)
    ok &= http_member.status == Member.Status.ACTIVE

    print('--- POST without CSRF token is rejected ---')
    c2 = Client(enforce_csrf_checks=True)
    c2.force_login(mgr)
    r = c2.post(reverse('manager:approve_member', args=[http_member.pk]))
    print('no-CSRF POST ->', r.status_code)
    ok &= r.status_code == 403

    print('--- audit entries written ---')
    actions = set(
        SystemConfiguration and Member and None or
        __import__('core.models', fromlist=['AuditLog']).AuditLog.objects
        .values_list('action', flat=True)
    )
    print('distinct actions include approval/rejection entries:',
          {'MEMBER_REGISTRATION_APPROVED', 'MEMBER_REGISTRATION_REJECTED'} <= actions)

    print('RESULT:', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
