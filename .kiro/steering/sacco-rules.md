# DTU SACCO — Project Rules and Standards

This steering file is automatically included in every Kiro session for this workspace.
It captures the institutional rules, roles, tech stack, and coding standards for the
**Web-Based Saving and Loan Management System for Debre Tabor University Saving and Credit Cooperative (DTU SACCO)**.

---

## 1. Project Identity

| Item | Value |
|------|-------|
| Organization | Debre Tabor University Saving and Credit Cooperative (DTU SACCO) |
| Active members | 609 permanent DTU employees |
| Legal basis | Federal Cooperative Societies Proclamation No. 985/2016 |
| Project type | Web-Based Saving and Loan Management System (SLMS) |
| Django project name | `dtu_sacco` |

---

## 2. Business Rules (BR1–BR14)

These rules are **non-negotiable**. Every model, view, serializer, and service that touches
financial or membership data must enforce them. Never hard-code the numeric values that have
a corresponding `SystemConfiguration` entry — always read from the database.

| ID | Rule | Configurable? |
|----|------|---------------|
| BR1 | Only permanent, salaried DTU employees may join. | No |
| BR2 | Minimum 10% of gross salary is deducted at source each month. The deduction adjusts when salary changes and can never fall below 10%. Each deduction is split **70% regular savings / 30% share capital**. | Split ratio: No; Floor: No |
| BR3 | Maximum loan amount = 6 × (voluntary savings + shares). | Multiplier: No |
| BR4 | Hard loan ceiling set in `SystemConfiguration` (default ETB 300,000). | Yes |
| BR5 | Loan tenor must be 12–60 monthly installments (inclusive). | No |
| BR6 | Loan application requires all four: (a) no active loan, (b) signed guarantor letter on file, (c) marital proof + spousal consent if married, (d) completed application form. | No |
| BR7 | No cash disbursements. Payment is by CBE cheque signed by exactly three officials (Board Chairman, Vice Chairman, Cashier/Accountant). | No |
| BR8 | Minimum 6 months of active membership before a loan application is accepted. | No |
| BR9 | Guarantor must be an active member who is not already guaranteeing another active loan. | No |
| BR10 | Loan applications are evaluated in strict First-Come, First-Served (FCFS) order based on submission timestamp and queue sequence number. | No |
| BR11 | Early repayment or full settlement carries no unearned (future) interest — principal balance only is charged. | No |
| BR12 | A member's queue position cannot be transferred, but may be postponed once for 3 months to 1 year. | No |
| BR13 | Repayment is mandatory. The Loan Committee may grant a grace period for severe documented hardship. Unexcused default triggers recovery from the guarantor. | No |
| BR14 | On transfer, retirement, or death, the loan must be settled from the member's savings balance or by direct payment. Any unsettled balance is recovered from the guarantor. | No |

---

## 3. User Roles (Strict — No Others)

There are **exactly five roles**. The label "Administrator" does not exist in this system.
DTU Finance is an external department, not a system actor.

| Role | Portal access | Key permissions |
|------|--------------|-----------------|
| **Manager** | Manager portal | Approve/reject member registrations, update `SystemConfiguration` parameters, review audit logs, oversee governance |
| **Accountant** | Accountant portal | Import Excel payroll deduction sheets, maintain savings/loan ledgers, calculate annual dividends, generate PDF/Excel reports |
| **Cashier** | Cashier portal | Record voluntary counter deposits/withdrawals, log CBE cheque disbursements (including 3 signatories), issue transaction receipts |
| **Loan Committee** | Loan Committee portal | Review queued loan applications in FCFS order, inspect automated eligibility and guarantor checks, approve or reject loans |
| **Member** | Member portal | View savings/shares/loan status/repayment schedule/queue position/dividends, submit online loan applications, download statements, use chatbot |

---

## 4. Django App Structure

The `dtu_sacco` project must contain these apps (one concern per app):

| App | Responsibility |
|-----|----------------|
| `accounts` | Custom `User` model (extends `AbstractBaseUser`), RBAC decorators, login/logout, role-based portal routing |
| `core` | `Member` profile, `SystemConfiguration`, `AuditLog`, shared utilities, base templates |
| `savings` | Compulsory savings, voluntary savings, share capital ledgers, payroll Excel import, voluntary-savings interest |
| `loans` | Loan applications, eligibility checks, FCFS queue, guarantor management, approval workflow, repayment schedules, early settlement, penalties, grace periods |
| `governance` | CBE cheque disbursement logging, dividend calculation and allocation, General Assembly approval flow |
| `reports` | PDF and Excel report generation (ReportLab + openpyxl), filtered audit-log views |
| `notifications` | SMS gateway integration, outbound SMS triggers, delivery-status logging |
| `chatbot` | Keyword/FAQ-based guidance chatbot for Member role |

---

## 5. Technology Stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.11+ |
| Web framework | Django 4.2 LTS |
| Database (dev) | SQLite 3 |
| Database (production) | PostgreSQL 15 or MySQL 8 |
| Frontend | HTML5, CSS3, Bootstrap 5, vanilla JavaScript |
| PDF export | ReportLab |
| Excel export / import | openpyxl |
| SMS | External HTTP/REST SMS gateway (configurable endpoint + API key in env) |
| Version control | Git / GitHub |
| Testing | Django `TestCase`, property-based tests with Hypothesis |
| IDE | Visual Studio Code |

---

## 6. Financial Parameters (Configurable via SystemConfiguration)

Do **not** hard-code these values anywhere in the codebase. Always read from `SystemConfiguration`.

| Parameter | Default | Description |
|-----------|---------|-------------|
| `loan_interest_rate` | 10% annual | Used in monthly amortization and interest splits |
| `voluntary_savings_interest_rate` | 7% compounding per annum | Credited periodically to voluntary savings accounts |
| `loan_ceiling` | ETB 300,000 | Maximum single loan amount |
| `dividend_distribution_enabled` | True | Gates the annual dividend allocation workflow |

---

## 7. External Boundaries

- **CBE (Commercial Bank of Ethiopia)**: No API integration. Cheque number, date, amount, and three signatories are logged manually by the Cashier.
- **DTU Finance**: Not a system actor. Issues structured `.xlsx` payroll deduction sheets that the Accountant uploads.
- **SMS Gateway**: External HTTPS/REST service. Failures must be logged without rolling back the triggering financial transaction.

---

## 8. Security and Audit Requirements

- All routes/views must enforce RBAC via a role-check decorator or mixin — no unauthenticated or wrong-role access.
- Passwords must use Django's default PBKDF2/bcrypt hashing (never plain-text or MD5).
- Forms and AJAX endpoints must include CSRF tokens; outputs must be HTML-escaped (XSS protection).
- Every financial posting, loan decision, CBE cheque entry, and configuration change must write an **immutable** `AuditLog` record containing: `user`, `timestamp`, `action`, `old_value` (JSON), `new_value` (JSON).
- Payroll imports and loan disbursements must run inside `transaction.atomic()`.

---

## 9. Performance Targets

| Metric | Target |
|--------|--------|
| Standard page / balance query | ≤ 2 seconds on DTU LAN |
| Batch payroll import (609 members) | ≤ 15 seconds |

---

## 10. Coding Conventions

- Follow PEP 8. Max line length 119 characters.
- Use Django class-based views (CBVs) with `LoginRequiredMixin` + a custom `RoleRequiredMixin`.
- Keep business-rule logic in service modules (`services.py` per app), not in views or models.
- Financial amounts are stored as `DecimalField(max_digits=15, decimal_places=2)` — never `FloatField`.
- All monetary arithmetic uses Python `Decimal`, never float.
- Model meta `ordering` must be set explicitly; never rely on undefined database ordering.
- Write a Django migration for every model change — no schema edits outside migrations.
- Every new service function must have at least one unit test in the app's `tests/` package.
