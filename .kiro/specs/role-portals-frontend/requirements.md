# Requirements Document — Role Portal Frontend (Phase 2)

## Introduction

This document specifies the complete web frontend for the DTU SACCO Saving and Loan
Management System: post-login role routing plus fully working dashboards, views, forms, and
templates for the five roles (Manager, Accountant, Cashier, Loan Committee, Member). It also
specifies the supporting data models in the `savings` and `loans` apps and the service-layer
functions those views delegate to. Phase 1 models (`User`, `Member`, `SystemConfiguration`,
`AuditLog`), mixins (`RoleRequiredMixin`), constants, and the seed configuration already exist
and are verified; this feature builds on them without modifying their semantics.

Business rules BR1–BR14 from the steering file are enforced in the service layer; views only
present results and capture input.

---

## Glossary

- **System**: the Django project `dtu_sacco`.
- **Portal**: a role-scoped URL namespace and template set under `portals/<role>/`.
- **SavingsAccount**: per-member balance record for compulsory savings, voluntary savings,
  and share capital.
- **SavingsTransaction**: append-style ledger row for one movement against a member balance.
- **LoanApplication**: a member's loan request with FCFS queue sequence and lifecycle status.
- **ChequeDisbursement**: CBE cheque record for a disbursed loan (BR7).
- **RepaymentSchedule**: monthly installment rows for a disbursed loan.
- **Payroll sheet**: a structured `.xlsx` file from DTU Finance listing monthly deductions.
- **Payoff figure**: principal-only early settlement amount (BR11).

---

## Requirements

### Requirement 1: Post-Login Role Routing

**User Story:** As any authenticated user, I want to land directly on my role's dashboard
after login, so that I never see another role's screens.

#### Acceptance Criteria

1. THE System SHALL provide a `RoleRedirectView` at the LOGIN_REDIRECT target that redirects
   MANAGER→`manager:dashboard`, ACCOUNTANT→`accountant:dashboard`, CASHIER→`cashier:dashboard`,
   LOAN_COMMITTEE→`committee:dashboard`, MEMBER→`member:dashboard`.
2. WHEN an authenticated user whose role has no mapped portal requests the redirect target,
   THEN THE System SHALL return HTTP 403.
3. WHEN an unauthenticated user requests the redirect target, THEN THE System SHALL redirect
   to the login page.
4. THE System SHALL set `LOGIN_REDIRECT_URL` to the redirect view's route and keep
   `LOGOUT_REDIRECT_URL` at the login page.

### Requirement 2: Savings Data Model

**User Story:** As an Accountant, I want per-member balances and a full movement ledger, so
that deposits, payroll deductions, interest, and dividends are traceable to the birr.

#### Acceptance Criteria

1. THE System SHALL define `savings.SavingsAccount` with a OneToOneField to `Member` and
   DecimalField(15,2) balances `compulsory_balance`, `voluntary_balance`,
   `share_capital_balance`, each defaulting to Decimal('0.00'), with explicit Meta ordering.
2. THE System SHALL define `savings.SavingsTransaction` with fields: account FK (CASCADE),
   txn_type choices DEPOSIT/WITHDRAWAL/PAYROLL_DEDUCTION/INTEREST_CREDIT,
   balance_category choices COMPULSORY/VOLUNTARY/SHARE, amount DecimalField(15,2) constrained
   positive, reference CharField, period_month CharField(7) nullable, timestamp auto_now_add,
   created_by FK to User (PROTECT), and Meta ordering `['-timestamp']`.
3. THE System SHALL create exactly one `SavingsAccount` per `Member` (created lazily on first
   posting) and shall never allow a negative balance.
4. WHEN any savings balance is mutated, THE System SHALL write one `SavingsTransaction`
   ledger row and one `AuditLog` entry in the same service call.

### Requirement 3: Savings Services

**User Story:** As a Cashier, I want deposit and withdrawal services that respect the bylaws,
so that counter transactions are always valid.

#### Acceptance Criteria

1. THE System SHALL provide `savings.services.record_voluntary_deposit(member, amount, user)`
   that validates amount > 0 as Decimal, credits `voluntary_balance`, writes the ledger row
   and audit entry, and returns the transaction.
2. THE System SHALL provide `savings.services.record_voluntary_withdrawal(member, amount, user)`
   that raises ValidationError when amount <= 0 or when amount exceeds `voluntary_balance`,
   debits the balance, writes the ledger row and audit entry, and returns the transaction.
3. THE System SHALL provide `savings.services.apply_payroll_deduction(member, gross_amount,
   month, user)` that computes the compulsory deduction as max(10% of Member.gross_salary,
   gross_amount as declared on the sheet), splits it 70% compulsory / 30% share capital using
   `core.constants`, posts both ledger rows, and rejects a duplicate period_month for the
   same member with ValidationError (BR2).
4. THE System SHALL provide `savings.services.credit_voluntary_interest(member, user)` that
   computes annual interest as voluntary_balance × rate/100 with `get_config(
   'voluntary_savings_interest_rate', cast=Decimal)` and posts an INTEREST_CREDIT ledger row.
5. THE System SHALL provide `savings.services.allocate_dividends(user)` that raises
   ValidationError when `get_config('dividend_distribution_enabled')` is false, and otherwise
   allocates a given net surplus proportionally to each active member's share_capital_balance
   using Decimal arithmetic, posting SHARE ledger rows and audit entries.

### Requirement 4: Loans Data Model

**User Story:** As a Loan Committee member, I want loan applications, cheque records, and
repayment schedules persisted, so that the FCFS queue and disbursement workflow are auditable.

#### Acceptance Criteria

1. THE System SHALL define `loans.LoanApplication` with fields: member FK (CASCADE),
   requested_amount DecimalField(15,2), tenor_months IntegerField, guarantor FK to Member
   (PROTECT, nullable), spousal_consent BooleanField default False, status choices
   QUEUED/POSTPONED/APPROVED/REJECTED/DISBURSED/SETTLED/DEFAULTED, queue_sequence
   IntegerField unique, submitted_at auto_now_add, decision_reason TextField blank,
   decided_by FK to User nullable (PROTECT), postponed_until DateField nullable, and Meta
   ordering `['queue_sequence']`.
2. THE System SHALL define `loans.ChequeDisbursement` with OneToOneField to LoanApplication,
   unique cheque_number CharField(50), cheque_date DateField, amount DecimalField(15,2),
   three signatory CharFields (chairman, vice_chairman, cashier_or_accountant), recorded_by
   FK to User (PROTECT), and explicit Meta ordering.
3. THE System SHALL define `loans.RepaymentSchedule` with loan FK (CASCADE), installment_no
   IntegerField, due_date DateField, amount_due/principal_component/interest_component
   DecimalField(15,2), paid BooleanField default False, and Meta ordering `['installment_no']`.
4. THE System SHALL guarantee that a member with a loan in status QUEUED/POSTPONED/APPROVED/
   DISBURSED cannot submit a new application (BR6 no-active-loan gate), enforced at model
   validation and service level.

### Requirement 5: Loans Services

**User Story:** As a Member, I want my loan application checked automatically against the
bylaws, so that I learn immediately whether I qualify.

#### Acceptance Criteria

1. THE System SHALL provide `loans.services.submit_application(member, requested_amount,
   tenor_months, guarantor, spousal_consent)` that enforces, in order: member status ACTIVE;
   no existing QUEUED/POSTPONED/APPROVED/DISBURSED application for the member (BR6);
   `validate_loan_eligibility` months gate (BR8); requested_amount <=
   `calculate_max_loan_amount(member)` (BR3/BR4); `validate_loan_tenor` (BR5); guarantor is
   an ACTIVE Member who is not already guaranteeing an active loan (BR9); spousal_consent
   True when Member.marital_status == MARRIED (BR6); then assigns queue_sequence =
   max existing + 1 and creates the QUEUED application with audit entry.
2. THE System SHALL provide `loans.services.decide_application(application, decision,
   reason, user)` where decision is APPROVED or REJECTED; WHEN the application is not the
   head of the pending FCFS queue, THEN THE System SHALL raise ValidationError citing BR10.
3. THE System SHALL provide `loans.services.postpone_application(application, months, user)`
   that allows postponement exactly once per application for 3 to 12 months, setting
   postponed_until and keeping the queue sequence, audited (BR12).
4. THE System SHALL provide `loans.services.disburse_loan(application, cheque_number,
   cheque_date, signatories, user)` that requires application status APPROVED, exactly three
   non-empty signatory names, and amount equal to requested_amount (BR7); it creates the
   ChequeDisbursement, marks status DISBURSED, generates RepaymentSchedule rows via monthly
   amortization using `get_config('loan_interest_rate', cast=Decimal)` with Decimal-only
   arithmetic and ROUND_HALF_UP to 2 dp, and writes an audit entry inside
   `transaction.atomic()`.
5. THE System SHALL provide `loans.services.payoff_figure(application)` returning the
   remaining unpaid principal total (BR11: no unearned interest).
6. WHEN any loan decision, disbursement, or schedule generation runs, THE System SHALL write
   an AuditLog entry with old_value/new_value JSON capturing the status transition.

### Requirement 6: Payroll Import (Accountant)

**User Story:** As an Accountant, I want to import DTU Finance's monthly `.xlsx` deduction
sheet once and atomically, so balances never end up half-posted.

#### Acceptance Criteria

1. THE System SHALL provide `savings.services.import_payroll_sheet(workbook, month, user)`
   that parses rows (employee_id, gross_amount), validates each employee_id resolves to an
   ACTIVE Member and each amount parses as a positive Decimal, and raises ValidationError
   naming the first invalid row without writing anything.
2. WHEN the month was already imported for any member on the sheet, THEN THE System SHALL
   reject the whole upload with a ValidationError citing the duplicate month.
3. THE System SHALL post all rows inside a single `transaction.atomic()` block, applying
   `apply_payroll_deduction` per member (BR2 split) and writing audit entries.
4. THE System SHALL render an upload form with CSRF protection and, after success, a summary
   showing rows imported, total compulsory credited, and total share capital credited.

### Requirement 7: Manager Portal

**User Story:** As a Manager, I want approvals, configuration, and audit visibility in one
portal, so that governance duties are performable without touching the shell.

#### Acceptance Criteria

1. THE System SHALL render a Manager dashboard with cards for pending member registrations,
   active members, active loans, and current configuration values.
2. THE System SHALL provide a pending-members list with approve/reject actions; approve sets
   status ACTIVE only when `is_permanent_employee` is True (BR1) and rejects are recorded
   with a reason; both write AuditLog entries.
3. THE System SHALL provide a SystemConfiguration form limited to the four seeded keys with
   Decimal/boolean validation and Manager-only RBAC; WHEN a non-MANAGER requests any Manager
   route, THEN THE System SHALL return HTTP 403.
4. THE System SHALL provide a filterable AuditLog list (action, model_name, date range)
   ordered most-recent-first.

### Requirement 8: Accountant Portal

**User Story:** As an Accountant, I want ledgers, imports, dividends, and report exports, so
that bookkeeping and statutory reporting are self-service.

#### Acceptance Criteria

1. THE System SHALL render an Accountant dashboard with cards for total compulsory savings,
   total voluntary savings, total share capital, and count of DISBURSED loans.
2. THE System SHALL provide a payroll import page implementing Requirement 6 end-to-end.
3. THE System SHALL provide a per-member savings ledger view (all SavingsTransaction rows
   newest-first) and a reports page offering Excel and PDF exports of the member ledger via
   openpyxl and ReportLab.
4. THE System SHALL provide a dividend allocation trigger calling
   `allocate_dividends` with a net-surplus Decimal input, gated by configuration.

### Requirement 9: Cashier Portal

**User Story:** As a Cashier, I want counter deposits/withdrawals and cheque disbursement
logging with receipts, so that daily operations are captured correctly.

#### Acceptance Criteria

1. THE System SHALL render a Cashier dashboard with cards for today's voluntary deposits,
   today's withdrawals, and APPROVED-but-not-yet-disbursed loan count.
2. THE System SHALL provide a deposit/withdrawal form with member lookup by employee_id and
   Decimal amount; WHEN a withdrawal exceeds the voluntary balance, THEN THE System SHALL
   re-render the form with a validation error and change nothing.
3. THE System SHALL provide a disbursement page listing APPROVED applications with a form
   capturing cheque number, date, and three signatory names; WHEN any signatory is blank or
   the amount differs from the approved amount, THEN THE System SHALL reject with
   ValidationError (BR7); on success the loan becomes DISBURSED with a schedule.
4. THE System SHALL provide a printable HTML receipt page for any recorded transaction or
   disbursement.

### Requirement 10: Loan Committee Portal

**User Story:** As a Loan Committee member, I want the FCFS queue with automated checks
visible, so that decisions are grounded in the bylaws.

#### Acceptance Criteria

1. THE System SHALL render a Committee dashboard with cards for QUEUED applications,
   APPROVED count, and REJECTED count.
2. THE System SHALL provide a queue view listing QUEUED then POSTPONED applications ordered
   by `queue_sequence` (BR10), with only the head QUEUED application actionable.
3. THE System SHALL provide an application detail page showing computed eligibility results
   (BR3/BR4 max amount, BR5 tenor validity, BR8 membership months), guarantor eligibility
   (BR9), and spousal-consent compliance (BR6).
4. THE System SHALL provide approve/reject/postpone forms; postpone accepts 3–12 months once
   per application (BR12); all decisions are audited.

### Requirement 11: Member Portal

**User Story:** As a Member, I want balances, loan status, application entry, schedule, and
statement downloads, so that I never need to visit the office for routine information.

#### Acceptance Criteria

1. THE System SHALL render a Member dashboard with cards for compulsory savings balance,
   voluntary savings balance, share capital balance, active loan principal balance, queue
   position when an application exists, and the next unpaid installment amount and due date.
2. THE System SHALL provide a loan application form enforcing Requirement 5 criteria
   client-displayed and server-enforced, blocking submission with readable errors when any
   BR3/BR4/BR5/BR6/BR8/BR9 check fails.
3. THE System SHALL provide a repayment schedule view for the member's DISBURSED loan and
   an early-settlement panel showing `payoff_figure` labeled principal-only (BR11).
4. THE System SHALL provide statement downloads producing an Excel ledger and a PDF
   statement for the signed-in member only.

### Requirement 12: Cross-Cutting Frontend Rules

**User Story:** As a Manager, I want every portal consistent and secured, so that the UI is
trustworthy.

#### Acceptance Criteria

1. THE System SHALL protect every portal view with `RoleRequiredMixin` carrying the exact
   allowed role for that portal and shall apply `LoginRequiredMixin` semantics for anonymous
   visitors.
2. THE System SHALL include `{% csrf_token %}` in every POST form and shall extend
   `templates/base.html` (Bootstrap 5 cards, tables, forms) in every new template.
3. THE System SHALL keep business logic in `services.py` modules; WHEN a view needs a
   decision, THEN THE view SHALL call the service and render its result or ValidationError.
4. THE System SHALL provide migrations for SavingsAccount, SavingsTransaction,
   LoanApplication, ChequeDisbursement, and RepaymentSchedule, generated via
   `makemigrations savings loans`.
5. THE System SHALL pass `python manage.py check` and `python manage.py migrate` cleanly
   after the feature is complete.

---

## Correctness Properties

1. Login redirect maps each of the five roles to its own dashboard URL and nothing else.
2. FCFS queue ordering: application list order equals ascending `queue_sequence`, and only
   the head QUEUED application can be decided.
3. No loan application is accepted with requested_amount greater than
   `calculate_max_loan_amount(member)` (which itself never exceeds the configured ceiling).
4. Voluntary withdrawal never produces a negative `voluntary_balance`.
5. Cheque disbursement requires exactly three non-empty signatories and an amount equal to
   the approved requested_amount.
6. Payroll import is atomic: after any mid-sheet failure, no member balance has changed.
7. Duplicate-month payroll imports are rejected in full.
8. Only MANAGER-role requests can reach any SystemConfiguration write route; all others
   receive HTTP 403.
9. Dividend allocation is impossible while `dividend_distribution_enabled` is false.
10. Every ledger mutation, loan decision, and disbursement writes an AuditLog entry.
