# Design Document — Role Portal Frontend (Phase 2)

## Overview

Phase 2 adds per-role web portals on top of the Phase 1 models. Each portal is a URL
namespace rendered with Bootstrap 5 templates. Business logic lives exclusively in
`services.py` files. Views are thin CBVs that call services and render results.

New models: `savings.SavingsAccount`, `savings.SavingsTransaction`,
`loans.LoanApplication`, `loans.ChequeDisbursement`, `loans.RepaymentSchedule`.

New service modules: `savings/services.py`, extended `loans/services.py`.

---

## Architecture

```
Request → RoleRequiredMixin → View (CBV) → service call → DB + AuditLog
                                        → Form validation → re-render on error
                                        → Redirect on success
```

Layer rules:
- Views: HTTP handling, form binding, success/error rendering. No BR logic.
- Services: enforce all BR1–BR14 checks, Decimal arithmetic, audit writes. No HTTP.
- Models: schema, field-level validators, clean(), FK constraints. No BR logic beyond
  field validation.

---

## Data Model Additions

### `savings.SavingsAccount`
| Field | Type | Notes |
|-------|------|-------|
| id | BigAutoField PK | |
| member | OneToOneField(core.Member, CASCADE) | related_name='savings_account' |
| compulsory_balance | DecimalField(15,2) | default 0.00 |
| voluntary_balance | DecimalField(15,2) | default 0.00 |
| share_capital_balance | DecimalField(15,2) | default 0.00 |
Meta: ordering=['member__employee_id']

### `savings.SavingsTransaction`
| Field | Type | Notes |
|-------|------|-------|
| id | BigAutoField PK | |
| account | FK(SavingsAccount, CASCADE) | related_name='transactions' |
| txn_type | CharField(25) | DEPOSIT/WITHDRAWAL/PAYROLL_DEDUCTION/INTEREST_CREDIT/DIVIDEND |
| balance_category | CharField(10) | COMPULSORY/VOLUNTARY/SHARE |
| amount | DecimalField(15,2) | always positive (validator) |
| reference | CharField(200) | description string |
| period_month | CharField(7) | nullable; format 'YYYY-MM' for payroll rows |
| timestamp | DateTimeField auto_now_add | |
| created_by | FK(User, PROTECT) | |
Meta: ordering=['-timestamp']

### `loans.LoanApplication`
| Field | Type | Notes |
|-------|------|-------|
| id | BigAutoField PK | |
| member | FK(Member, CASCADE) | |
| requested_amount | DecimalField(15,2) | |
| tenor_months | IntegerField | 12–60 |
| guarantor | FK(Member, PROTECT, null) | related_name='guaranteed_loans' |
| spousal_consent | BooleanField default False | |
| status | CharField(15) | QUEUED/POSTPONED/APPROVED/REJECTED/DISBURSED/SETTLED/DEFAULTED |
| queue_sequence | IntegerField unique | auto-assigned; ascending FCFS |
| submitted_at | DateTimeField auto_now_add | |
| decision_reason | TextField blank | |
| decided_by | FK(User, PROTECT, null) | |
| postponed_until | DateField null | |
Meta: ordering=['queue_sequence']

### `loans.ChequeDisbursement`
| Field | Type | Notes |
|-------|------|-------|
| id | BigAutoField PK | |
| loan | OneToOneField(LoanApplication, CASCADE) | |
| cheque_number | CharField(50) unique | |
| cheque_date | DateField | |
| amount | DecimalField(15,2) | must equal loan.requested_amount |
| chairman | CharField(200) | Board Chairman signatory |
| vice_chairman | CharField(200) | |
| cashier_or_accountant | CharField(200) | third signatory |
| recorded_by | FK(User, PROTECT) | |
Meta: ordering=['-cheque_date']

### `loans.RepaymentSchedule`
| Field | Type | Notes |
|-------|------|-------|
| id | BigAutoField PK | |
| loan | FK(LoanApplication, CASCADE) | |
| installment_no | IntegerField | 1-based |
| due_date | DateField | monthly from disbursement date |
| amount_due | DecimalField(15,2) | constant monthly payment |
| principal_component | DecimalField(15,2) | |
| interest_component | DecimalField(15,2) | |
| paid | BooleanField default False | |
Meta: ordering=['installment_no']

---

## Service Layer

### `savings/services.py`

```python
def get_or_create_account(member) -> SavingsAccount
def record_voluntary_deposit(member, amount: Decimal, user) -> SavingsTransaction
def record_voluntary_withdrawal(member, amount: Decimal, user) -> SavingsTransaction
def apply_payroll_deduction(member, gross_amount: Decimal, month: str, user)
def import_payroll_sheet(workbook, month: str, user)  # openpyxl workbook, atomic
def credit_voluntary_interest(member, user)
def allocate_dividends(net_surplus: Decimal, user)
```

### Extended `loans/services.py`

```python
# already exists:
def calculate_max_loan_amount(member) -> Decimal
def validate_loan_tenor(months)
def validate_loan_eligibility(member)

# new:
def submit_application(member, requested_amount, tenor_months, guarantor, spousal_consent) -> LoanApplication
def decide_application(application, decision: str, reason: str, user) -> LoanApplication
def postpone_application(application, months: int, user) -> LoanApplication
def disburse_loan(application, cheque_number, cheque_date, chairman, vice_chairman,
                   cashier_or_accountant, user) -> ChequeDisbursement  # inside atomic()
def payoff_figure(application) -> Decimal  # principal-only
def build_amortization_schedule(principal: Decimal, annual_rate: Decimal,
                                  tenor: int, start_date) -> list[dict]
```

Amortization formula (monthly reducing-balance):
```
monthly_rate = annual_rate / 12 / 100
monthly_payment = principal × monthly_rate / (1 − (1+monthly_rate)^(−tenor))
```
All arithmetic in Decimal, ROUND_HALF_UP to 2 dp.

---

## View and URL Layout

### Post-Login Redirect (`accounts/views.py`)

```python
class RoleRedirectView(LoginRequiredMixin, View):
    ROLE_MAP = {
        'MANAGER':        'manager:dashboard',
        'ACCOUNTANT':     'accountant:dashboard',
        'CASHIER':        'cashier:dashboard',
        'LOAN_COMMITTEE': 'committee:dashboard',
        'MEMBER':         'member:dashboard',
    }
    def get(self, request):
        target = self.ROLE_MAP.get(request.user.role)
        if not target:
            raise PermissionDenied
        return redirect(target)
```

Wire in `accounts/urls.py` at `path('portal/', RoleRedirectView.as_view(), name='portal')`.
Set `LOGIN_REDIRECT_URL = '/accounts/portal/'` in `base.py`.

### Manager Portal (`portals/manager/`)

| URL | View | Name |
|-----|------|------|
| `dashboard/` | `ManagerDashboardView` | `dashboard` |
| `members/` | `PendingMembersListView` | `pending_members` |
| `members/<pk>/approve/` | `ApproveMemberView` | `approve_member` |
| `members/<pk>/reject/` | `RejectMemberView` | `reject_member` |
| `config/` | `SystemConfigView` | `system_config` |
| `audit/` | `AuditLogListView` | `audit_log` |

### Accountant Portal (`portals/accountant/`)

| URL | View | Name |
|-----|------|------|
| `dashboard/` | `AccountantDashboardView` | `dashboard` |
| `payroll/import/` | `PayrollImportView` | `payroll_import` |
| `ledger/<int:member_pk>/` | `MemberLedgerView` | `member_ledger` |
| `reports/` | `ReportsView` | `reports` |
| `reports/excel/<int:member_pk>/` | `ExcelExportView` | `export_excel` |
| `reports/pdf/<int:member_pk>/` | `PdfExportView` | `export_pdf` |
| `dividends/` | `DividendAllocateView` | `dividends` |

### Cashier Portal (`portals/cashier/`)

| URL | View | Name |
|-----|------|------|
| `dashboard/` | `CashierDashboardView` | `dashboard` |
| `deposit/` | `DepositView` | `deposit` |
| `withdrawal/` | `WithdrawalView` | `withdrawal` |
| `disburse/` | `DisburseListView` | `disburse_list` |
| `disburse/<int:pk>/` | `DisburseFormView` | `disburse_form` |
| `receipt/<str:txn_type>/<int:pk>/` | `ReceiptView` | `receipt` |

### Loan Committee Portal (`portals/loan_committee/`)

| URL | View | Name |
|-----|------|------|
| `dashboard/` | `CommitteeDashboardView` | `dashboard` |
| `queue/` | `LoanQueueView` | `queue` |
| `queue/<int:pk>/` | `ApplicationDetailView` | `app_detail` |
| `queue/<int:pk>/decide/` | `DecideView` | `decide` |
| `queue/<int:pk>/postpone/` | `PostponeView` | `postpone` |

### Member Portal (`portals/member/`)

| URL | View | Name |
|-----|------|------|
| `dashboard/` | `MemberDashboardView` | `dashboard` |
| `apply/` | `LoanApplicationView` | `loan_apply` |
| `schedule/` | `RepaymentScheduleView` | `schedule` |
| `statements/` | `StatementsView` | `statements` |
| `statements/excel/` | `MemberExcelView` | `dl_excel` |
| `statements/pdf/` | `MemberPdfView` | `dl_pdf` |

---

## Template Structure

```
templates/
├── base.html                              (Phase 1 — unchanged)
├── 403.html                               (Phase 1 — unchanged)
├── accounts/
│   └── login.html                         (Phase 1 — unchanged)
└── portals/
    ├── manager/
    │   ├── dashboard.html
    │   ├── pending_members.html
    │   ├── system_config.html
    │   └── audit_log.html
    ├── accountant/
    │   ├── dashboard.html
    │   ├── payroll_import.html
    │   ├── member_ledger.html
    │   └── reports.html
    ├── cashier/
    │   ├── dashboard.html
    │   ├── deposit.html
    │   ├── withdrawal.html
    │   ├── disburse_list.html
    │   ├── disburse_form.html
    │   └── receipt.html
    ├── loan_committee/
    │   ├── dashboard.html
    │   ├── queue.html
    │   ├── app_detail.html
    │   ├── decide.html
    │   └── postpone.html
    └── member/
        ├── dashboard.html
        ├── loan_apply.html
        ├── schedule.html
        └── statements.html
```

---

## Error Handling

- `ValidationError` from services → caught in view, added to `form.add_error(None, ...)`, re-render form.
- `PermissionDenied` → 403.html.
- `Member.DoesNotExist` on employee_id lookup → form error.
- Payment/disbursement amount mismatch → form error (BR7).

---

## Security Notes

- Every portal CBV: `RoleRequiredMixin(allowed_roles=[Role.X])` + `LoginRequiredMixin` (inherited).
- All POST forms: `{% csrf_token %}`.
- Template: auto-escaping on (Django default). No `mark_safe` / `|safe`.
- Financial fields: `DecimalField`; all arithmetic in `decimal.Decimal`; `ROUND_HALF_UP` to 2 dp.
- Payroll import: wrapped in `transaction.atomic()`.
- `audit_write` called after every financial mutation and every loan decision.
