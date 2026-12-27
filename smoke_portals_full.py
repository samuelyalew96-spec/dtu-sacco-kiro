"""
Standalone end-to-end smoke runner for all role portals.
Usage: python smoke_portals_full.py
Covers: savings deposits/withdrawals, payroll import (atomic + duplicate
rejection), loan application gates (BR3/BR4/BR5/BR6/BR8/BR9), FCFS decisions
(BR10), postponement (BR12), cheque disbursement (BR7), schedule + principal-only
payoff (BR11), dividend gating, report exports, and cross-role RBAC.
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
from django.core.exceptions import ValidationError  # noqa: E402
from django.test import Client  # noqa: E402
from django.urls import reverse  # noqa: E402

from accounts.models import Role, User  # noqa: E402
from core.models import Member, SystemConfiguration  # noqa: E402
from core.services import (  # noqa: E402
    approve_member_registration,
    update_system_configuration,
)
from loans.models import ChequeDisbursement, LoanApplication, RepaymentSchedule  # noqa: E402
from loans.services import (  # noqa: E402
    decide_application,
    disburse_loan,
    payoff_figure,
    postpone_application,
    submit_application,
    validate_guarantor,
)
from savings.services import (  # noqa: E402
    allocate_dividends,
    import_payroll_sheet,
    record_voluntary_deposit,
    record_voluntary_withdrawal,
)

settings.ALLOWED_HOSTS.append('testserver')


def ensure_user(username, role, password='Passw0rd!'):
    user = User.objects.filter(username=username).first()
    if user is None:
        user = User.objects.create_user(
            username=username, email=username + '@example.com',
            password=password, role=role,
        )
    return user


def ensure_member(username, suffix, permanent=True, married=False,
                   joined=date(2025, 1, 1)):
    user = ensure_user(username, Role.MEMBER)
    LoanApplication.objects.filter(member__user=user).delete()
    LoanApplication.objects.filter(guarantor__user=user).delete()
    Member.objects.filter(user=user).delete()
    member = Member.objects.create(
        user=user,
        employee_id='DTU-' + suffix,
        full_name='Member ' + suffix,
        national_id='NAT-' + suffix,
        gender=Member.Gender.MALE,
        marital_status=(Member.MaritalStatus.MARRIED if married
                        else Member.MaritalStatus.SINGLE),
        phone_number='0912000' + suffix[-2:],
        department='IT', job_title='Officer',
        gross_salary=Decimal('10000.00'),
        date_joined_cooperative=joined,
        status=Member.Status.INACTIVE,
        is_permanent_employee=permanent,
    )
    approve_member_registration(member, ensure_user('smoke_manager', Role.MANAGER))
    member.refresh_from_db()
    return member


def expect_validation_error(label, fn):
    try:
        fn()
        print(f'{label}: FAIL (no error raised)')
        return False
    except ValidationError:
        print(f'{label}: blocked (ValidationError)')
        return True


def main():
    ok = True
    users = {role: ensure_user('smoke_' + role.lower(), role) for role in Role.values}

    applicant = ensure_member('smoke_loan_applicant', '0101', married=False)
    guarantor = ensure_member('smoke_loan_guarantor', '0102', married=True)

    print('--- savings deposit / withdrawal ---')
    txn = record_voluntary_deposit(applicant, '5000', users[Role.CASHIER])
    applicant_account = txn.account
    print('deposit posted:', txn.amount == Decimal('5000.00'))
    ok &= txn.amount == Decimal('5000.00')
    ok &= expect_validation_error(
        'over-balance withdrawal',
        lambda: record_voluntary_withdrawal(applicant, '999999', users[Role.CASHIER]),
    )
    txn2 = record_voluntary_withdrawal(applicant, '1000', users[Role.CASHIER])
    applicant_account.refresh_from_db()
    print('withdrawal leaves balance 4000:',
          applicant_account.voluntary_balance == Decimal('4000.00'))
    ok &= applicant_account.voluntary_balance == Decimal('4000.00')

    print('--- payroll import (BR2 split, atomic, duplicate month) ---')
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(['employee_id', 'gross_amount'])
    ws.append([applicant.employee_id, 1500])
    ws.append([guarantor.employee_id, 2000])
    summary = import_payroll_sheet(wb, '2026-11', users[Role.ACCOUNTANT])
    print('import summary:', summary)
    ok &= summary['rows'] == 2
    applicant_account.refresh_from_db()
    expected_compulsory = Decimal('1500.00') * Decimal('0.70')
    expected_share = Decimal('1500.00') * Decimal('0.30')
    got_compulsory_delta = applicant_account.compulsory_balance
    got_share_delta = applicant_account.share_capital_balance
    print('compulsory posted:', got_compulsory_delta == expected_compulsory,
          '| share posted:', got_share_delta == expected_share)
    ok &= got_compulsory_delta == expected_compulsory
    ok &= got_share_delta == expected_share
    wb2 = Workbook()
    ws2 = wb2.active
    ws2.append(['employee_id', 'gross_amount'])
    ws2.append([applicant.employee_id, 1500])
    ok &= expect_validation_error(
        'duplicate month import',
        lambda: import_payroll_sheet(wb2, '2026-11', users[Role.ACCOUNTANT]),
    )
    wb3 = Workbook()
    ws3 = wb3.active
    ws3.append(['employee_id', 'gross_amount'])
    ws3.append(['DTU-UNKNOWN', 1500])
    ok &= expect_validation_error(
        'unknown member row aborts batch',
        lambda: import_payroll_sheet(wb3, '2026-12', users[Role.ACCOUNTANT]),
    )

    print('--- loan application gates ---')
    ceiling = SystemConfiguration.objects.get(key='loan_ceiling').value
    print('configured ceiling:', ceiling)
    max_eligible = Decimal('24000.00')  # 6 × (4000 voluntary + 0 shares at apply time)
    ok &= expect_validation_error(
        'over-ceiling request (BR3/BR4)',
        lambda: submit_application(applicant, '299999', 12, guarantor, False),
    )
    ok &= expect_validation_error(
        'tenor below 12 (BR5)',
        lambda: submit_application(applicant, '20000', 11, guarantor, False),
    )
    ok &= expect_validation_error(
        'tenor above 60 (BR5)',
        lambda: submit_application(applicant, '20000', 61, guarantor, False),
    )
    ok &= expect_validation_error(
        'self-guarantee (BR9)',
        lambda: submit_application(applicant, '20000', 12, applicant, False),
    )
    ok &= expect_validation_error(
        'married applicant without consent (BR6)',
        lambda: submit_application(guarantor, '5000', 12, applicant, False),
    )
    fresh_member = ensure_member('smoke_too_new', '0103', joined=date(2026, 12, 1))
    ok &= expect_validation_error(
        'membership < 6 months (BR8)',
        lambda: submit_application(fresh_member, '1000', 12, guarantor, False),
    )

    application_one = submit_application(applicant, '20000', 24, guarantor, False)
    print('application one queued as #', application_one.queue_sequence)
    ok &= application_one.status == LoanApplication.Status.QUEUED
    ok &= expect_validation_error(
        'second application while active (BR6)',
        lambda: submit_application(applicant, '5000', 12, guarantor, False),
    )
    ok &= expect_validation_error(
        'guarantor locked after submission (BR9)',
        lambda: validate_guarantor(guarantor, fresh_member),
    )

    application_two = submit_application(guarantor, '3000', 12, applicant, True)
    print('application two queued as #', application_two.queue_sequence)

    print('--- committee decisions (BR10) and postponement (BR12) ---')
    ok &= expect_validation_error(
        'decide non-head application (BR10)',
        lambda: decide_application(application_two, 'APPROVED', 'out of turn',
                                   users[Role.LOAN_COMMITTEE]),
    )
    ok &= expect_validation_error(
        'reject without reason',
        lambda: decide_application(application_one, 'REJECTED', '',
                                   users[Role.LOAN_COMMITTEE]),
    )
    postpone_application(application_two, 3, users[Role.LOAN_COMMITTEE])
    application_two.refresh_from_db()
    print('postponed until:', application_two.postponed_until)
    ok &= application_two.status == LoanApplication.Status.POSTPONED
    ok &= expect_validation_error(
        'postpone beyond 12 months (BR12)',
        lambda: postpone_application(application_two, 13, users[Role.LOAN_COMMITTEE]),
    )
    decide_application(application_one, 'APPROVED', 'meets all bylaw checks',
                       users[Role.LOAN_COMMITTEE])
    application_one.refresh_from_db()
    print('head application committee-approved:',
          application_one.status == LoanApplication.Status.COMMITTEE_APPROVED)
    ok &= application_one.status == LoanApplication.Status.COMMITTEE_APPROVED
    decide_application(application_one, 'APPROVED', 'final manager sign-off',
                       users[Role.MANAGER])
    application_one.refresh_from_db()
    print('manager final sign-off:', application_one.status == LoanApplication.Status.APPROVED)
    ok &= application_one.status == LoanApplication.Status.APPROVED

    print('--- cheque disbursement (BR7) + schedule + payoff (BR11) ---')
    ok &= expect_validation_error(
        'disbursement missing signatory (BR7)',
        lambda: disburse_loan(application_one, '', '2026-12-22', 'A', 'B', '',
                              users[Role.CASHIER]),
    )
    cheque = disburse_loan(
        application_one, 'CBE-SMOKE-001', '2026-12-22',
        'Chairman Name', 'Vice Name', 'Cashier Name',
        users[Role.CASHIER],
    )
    application_one.refresh_from_db()
    rows = list(RepaymentSchedule.objects.filter(loan=application_one))
    payoff = payoff_figure(application_one)
    principal_sum = sum((r.principal_component for r in rows), Decimal('0.00'))
    print('disbursed:', application_one.status == LoanApplication.Status.DISBURSED,
          '| schedule rows:', len(rows),
          '| principal sum:', principal_sum, '| payoff:', payoff)
    ok &= application_one.status == LoanApplication.Status.DISBURSED
    ok &= len(rows) == application_one.tenor_months == 24
    ok &= principal_sum == application_one.requested_amount
    ok &= payoff == application_one.requested_amount

    print('--- dividend gating and allocation ---')
    update_system_configuration('dividend_distribution_enabled', 'False',
                                users[Role.MANAGER])
    ok &= expect_validation_error(
        'dividends while disabled',
        lambda: allocate_dividends('1000', users[Role.ACCOUNTANT]),
    )
    update_system_configuration('dividend_distribution_enabled', 'True',
                                users[Role.MANAGER])
    credited = allocate_dividends('1200', users[Role.ACCOUNTANT])
    print('dividends credited to members:', credited)
    ok &= credited >= 2

    print('--- HTTP flows across portals ---')
    c_cash = Client(); c_cash.force_login(users[Role.CASHIER])
    r = c_cash.post(reverse('cashier:deposit'), {
        'employee_id': guarantor.employee_id, 'amount': '700',
    })
    txn_pk = r.url.rsplit('/', 2)[-2] if r.status_code == 302 else None
    print('cashier HTTP deposit ->', r.status_code, r.get('Location', ''))
    ok &= r.status_code == 302
    if txn_pk:
        r = c_cash.get(reverse('cashier:receipt_txn', args=[int(txn_pk)]))
        print('receipt page ->', r.status_code)
        ok &= r.status_code == 200

    c_acc = Client(); c_acc.force_login(users[Role.ACCOUNTANT])
    for name in ('accountant:dashboard', 'accountant:payroll_import',
                 'accountant:member_ledger', 'accountant:reports'):
        r = c_acc.get(reverse(name))
        print('accountant GET', name, '->', r.status_code)
        ok &= r.status_code == 200
    r = c_acc.get(reverse('accountant:export_excel', args=[applicant.pk]))
    print('accountant excel export ->', r.status_code, r.get('Content-Type', ''))
    ok &= r.status_code == 200 and 'spreadsheet' in r['Content-Type']
    r = c_acc.get(reverse('accountant:export_pdf', args=[applicant.pk]))
    print('accountant pdf export ->', r.status_code, r.get('Content-Type', ''))
    ok &= r.status_code == 200 and r['Content-Type'] == 'application/pdf'
    r = c_acc.post(reverse('accountant:dividends'), {'net_surplus': '500'})
    print('dividend HTTP POST ->', r.status_code, r.get('Location', ''))
    ok &= r.status_code == 302

    c_com = Client(); c_com.force_login(users[Role.LOAN_COMMITTEE])
    for name in ('committee:dashboard', 'committee:queue'):
        r = c_com.get(reverse(name))
        print('committee GET', name, '->', r.status_code)
        ok &= r.status_code == 200
    r = c_com.get(reverse('committee:app_detail', args=[application_two.pk]))
    print('committee app detail ->', r.status_code)
    ok &= r.status_code == 200

    member_user = applicant.user
    c_mem = Client(); c_mem.force_login(member_user)
    for name in ('member:dashboard', 'member:schedule', 'member:statements'):
        r = c_mem.get(reverse(name))
        print('member GET', name, '->', r.status_code)
        ok &= r.status_code == 200
    r = c_mem.get(reverse('member:dl_excel'))
    print('member excel download ->', r.status_code, r.get('Content-Type', ''))
    ok &= r.status_code == 200 and 'spreadsheet' in r['Content-Type']
    r = c_mem.get(reverse('member:dl_pdf'))
    print('member pdf download ->', r.status_code, r.get('Content-Type', ''))
    ok &= r.status_code == 200 and r['Content-Type'] == 'application/pdf'
    r = c_mem.get(reverse('member:loan_apply'))
    print('member apply page (blocked by active loan) ->', r.status_code)
    ok &= r.status_code == 200

    print('--- RBAC cross-role blocks ---')
    checks = [
        (users[Role.MEMBER], 'accountant:dashboard'),
        (users[Role.ACCOUNTANT], 'committee:queue'),
        (users[Role.LOAN_COMMITTEE], 'cashier:deposit'),
        (users[Role.CASHIER], 'member:dashboard'),
        (users[Role.MEMBER], 'manager:dashboard'),
    ]
    for user, name in checks:
        c = Client(); c.force_login(user)
        r = c.get(reverse(name))
        print(f'RBAC {user.role} -> {name} = {r.status_code}')
        ok &= r.status_code == 403

    print('--- member without profile is refused own portal ---')
    c_np = Client(); c_np.force_login(users[Role.MEMBER])  # smoke_member has no Member row
    r = c_np.get(reverse('member:dashboard'))
    print('profile-less member dashboard ->', r.status_code)
    ok &= r.status_code == 403

    print('RESULT:', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
