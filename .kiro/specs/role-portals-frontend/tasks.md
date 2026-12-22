# Implementation Plan — Role Portal Frontend (Phase 2)

## Tasks

- [ ] 1. Savings models and migrations
  - [ ] 1.1 Implement `savings/models.py` with SavingsAccount and SavingsTransaction, plus admin registration, and generate migrations
    - Create `savings/models.py` defining SavingsAccount (OneToOne to core.Member; DecimalField balances compulsory_balance, voluntary_balance, share_capital_balance default Decimal('0.00'); Meta ordering ['member__employee_id']) and SavingsTransaction (FK account CASCADE; txn_type DEPOSIT/WITHDRAWAL/PAYROLL_DEDUCTION/INTEREST_CREDIT/DIVIDEND; balance_category COMPULSORY/VOLUNTARY/SHARE; amount DecimalField with positive validator; reference CharField; period_month CharField(7) nullable; timestamp auto_now_add; created_by FK User PROTECT; Meta ordering ['-timestamp']).
    - Register both models in `savings/admin.py` read-mostly.
    - Run `python manage.py makemigrations savings` and `python manage.py migrate savings`.
    - _Requirements: 2_

- [ ] 2. Savings services
  - [ ] 2.1 Implement deposit, withdrawal, payroll, interest, and dividend services in `savings/services.py`
    - Implement: get_or_create_account(member); record_voluntary_deposit(member, amount, user); record_voluntary_withdrawal(member, amount, user) rejecting amount <= 0 or exceeding voluntary_balance; apply_payroll_deduction(member, gross_amount, month, user) using COMPULSORY_SAVINGS_RATIO/COMPULSORY_SHARE_RATIO from core.constants, rejecting duplicate period_month; import_payroll_sheet(workbook, month, user) validating employee_id resolution and positive Decimal amounts, rejecting duplicate months, posting all rows atomically inside transaction.atomic(); credit_voluntary_interest(member, user) using get_config('voluntary_savings_interest_rate'); allocate_dividends(net_surplus, user) gated by get_config('dividend_distribution_enabled').
    - Every mutation posts a SavingsTransaction ledger row and calls core.services.audit_write.
    - _Requirements: 3, 6_

- [ ] 3. Loans models and migrations
  - [ ] 3.1 Implement `loans/models.py` with LoanApplication, ChequeDisbursement, and RepaymentSchedule, plus admin registration, and generate migrations
    - Fields per design: LoanApplication (member FK, requested_amount DecimalField, tenor_months IntegerField, guarantor FK nullable PROTECT, spousal_consent BooleanField, status choices QUEUED/POSTPONED/APPROVED/REJECTED/DISBURSED/SETTLED/DEFAULTED, queue_sequence unique IntegerField, submitted_at auto_now_add, decision_reason blank TextField, decided_by FK nullable, postponed_until nullable DateField; Meta ordering ['queue_sequence']); ChequeDisbursement (loan OneToOne, unique cheque_number, cheque_date, amount DecimalField, chairman/vice_chairman/cashier_or_accountant CharFields, recorded_by FK PROTECT; Meta ordering ['-cheque_date']); RepaymentSchedule (loan FK CASCADE, installment_no, due_date, amount_due/principal_component/interest_component DecimalField, paid BooleanField default False; Meta ordering ['installment_no']).
    - Register models in `loans/admin.py`.
    - Run `python manage.py makemigrations loans` and `python manage.py migrate loans`.
    - _Requirements: 4_

- [ ] 4. Loans services
  - [ ] 4.1 Extend `loans/services.py` with application, decision, postponement, disbursement, schedule, and payoff services
    - Implement: submit_application enforcing member ACTIVE; no existing QUEUED/POSTPONED/APPROVED/DISBURSED application (BR6); validate_loan_eligibility (BR8); requested_amount <= calculate_max_loan_amount (BR3/BR4); validate_loan_tenor (BR5); guarantor ACTIVE and not guaranteeing an active application/loan (BR9); spousal_consent required when member.marital_status == MARRIED (BR6); assign queue_sequence = max+1; audit entry. decide_application(application, decision, reason, user) enforcing BR10 head-of-queue rule for APPROVED/REJECTED. postpone_application(application, months, user) allowing one postponement of 3–12 months (BR12). disburse_loan(application, cheque_number, cheque_date, chairman, vice_chairman, cashier_or_accountant, user) requiring APPROVED status, three non-empty signatories, amount equal to requested_amount (BR7), wrapped in transaction.atomic(), creating ChequeDisbursement, marking DISBURSED, and generating RepaymentSchedule rows via build_amortization_schedule using get_config('loan_interest_rate') with Decimal-only arithmetic and ROUND_HALF_UP. payoff_figure(application) returning unpaid principal total (BR11). build_amortization_schedule(principal, annual_rate, tenor, start_date) monthly reducing-balance.
    - All decisions and disbursements write audit entries capturing old/new status.
    - _Requirements: 5_

- [ ] 5. Post-login role routing
  - [ ] 5.1 Implement RoleRedirectView in `accounts/views.py`, wire accounts/urls.py, and update LOGIN_REDIRECT_URL
    - accounts/views.py: RoleRedirectView(LoginRequiredMixin, View) with ROLE_MAP redirect target per role, raising PermissionDenied for unmapped roles; keep view code minimal.
    - accounts/urls.py: add path('portal/', name='portal') before login/logout patterns.
    - settings/base.py: LOGIN_REDIRECT_URL = '/accounts/portal/'.
    - Verify with `python manage.py check`.
    - _Requirements: 1_

- [ ] 6. Manager portal views, URLs, templates
  - [ ] 6.1 Implement Manager dashboard, member approval list/actions, config form, and audit viewer
    - portals/manager/views.py: ManagerDashboardView (cards: pending registrations, active members, active loans, config values); PendingMembersListView (status INACTIVE ordered by date_joined_cooperative); ApproveMemberView and RejectMemberView POST views validating BR1 (is_permanent_employee) via core.models.Member.save()/full_clean and writing audit entries; SystemConfigView rendering a ModelForm-style page limited to the four seeded keys with Decimal/boolean validation and Manager-only access; AuditLogListView with filters (action, model_name, date range) ordered most-recent-first.
    - portals/manager/urls.py: dashboard/, members/, members/<int:pk>/approve/, members/<int:pk>/reject/, config/, audit/ with names dashboard, pending_members, approve_member, reject_member, system_config, audit_log.
    - templates/portals/manager/: dashboard.html, pending_members.html, system_config.html, audit_log.html extending base.html with Bootstrap cards/tables/forms and {% csrf_token %} on POST forms.
    - _Requirements: 7_

- [ ] 7. Accountant portal views, URLs, templates, exports
  - [ ] 7.1 Implement Accountant dashboard, payroll import, member ledger, reports exports, dividend trigger
    - portals/accountant/views.py: AccountantDashboardView (totals of the three balances and DISBURSED loan count); PayrollImportView with upload form (month + .xlsx file), parsing via openpyxl.load_workbook, delegating to savings.services.import_payroll_sheet, rendering a summary (rows, total compulsory, total share credited); MemberLedgerView showing SavingsTransaction rows newest-first for a chosen member; ReportsView with links; ExcelExportView (openpyxl HttpResponse) and PdfExportView (ReportLab platypus table) exporting a member's ledger; DividendAllocateView POSTing net_surplus Decimal to savings.services.allocate_dividends.
    - portals/accountant/urls.py: dashboard/, payroll/import/, ledger/<int:member_pk>/, reports/, reports/excel/<int:member_pk>/, reports/pdf/<int:member_pk>/, dividends/.
    - templates/portals/accountant/: dashboard.html, payroll_import.html, member_ledger.html, reports.html.
    - _Requirements: 8_

- [ ] 8. Cashier portal views, URLs, templates, receipt
  - [ ] 8.1 Implement Cashier dashboard, deposit/withdrawal forms, disbursement list/form, printable receipt
    - portals/cashier/views.py: CashierDashboardView (today's voluntary deposits/withdrawals totals; APPROVED-not-disbursed count); DepositView and WithdrawalView with employee_id + Decimal amount forms delegating to savings.services (Member lookup errors and ValidationError surfaced as form errors); DisburseListView listing APPROVED applications; DisburseFormView capturing cheque_number, cheque_date, three signatory names, delegating to loans.services.disburse_loan; ReceiptView rendering a printable HTML receipt for a SavingsTransaction or ChequeDisbursement.
    - portals/cashier/urls.py: dashboard/, deposit/, withdrawal/, disburse/, disburse/<int:pk>/, receipt/<str:txn_type>/<int:pk>/.
    - templates/portals/cashier/: dashboard.html, deposit.html, withdrawal.html, disburse_list.html, disburse_form.html, receipt.html.
    - _Requirements: 9_

- [ ] 9. Loan Committee portal views, URLs, templates
  - [ ] 9.1 Implement Committee dashboard, FCFS queue, application detail with checks, decide/postpone forms
    - portals/loan_committee/views.py: CommitteeDashboardView (QUEUED/APPROVED/REJECTED counts); LoanQueueView listing QUEUED then POSTPONED ordered by queue_sequence with only the head QUEUED entry flagged actionable (BR10); ApplicationDetailView showing computed eligibility (max amount via calculate_max_loan_amount, tenor validity, months_active), guarantor eligibility (BR9 status check), spousal-consent compliance (BR6); DecideView POSTing decision APPROVED/REJECTED with reason delegating to loans.services.decide_application; PostponeView POSTing months 3–12 delegating to loans.services.postpone_application.
    - portals/loan_committee/urls.py: dashboard/, queue/, queue/<int:pk>/, queue/<int:pk>/decide/, queue/<int:pk>/postpone/.
    - templates/portals/loan_committee/: dashboard.html, queue.html, app_detail.html, decide.html, postpone.html.
    - _Requirements: 10_

- [ ] 10. Member portal views, URLs, templates, statements
  - [ ] 10.1 Implement Member dashboard, loan application form, schedule view, statement downloads
    - portals/member/views.py: MemberDashboardView resolving request.user.member_profile and SavingsAccount (cards: three balances, active loan principal outstanding, queue position when an application exists, next unpaid installment due date/amount); LoanApplicationView with amount/tenor/guarantor employee_id/spousal consent fields delegating to loans.services.submit_application and rendering service ValidationError messages; RepaymentScheduleView listing RepaymentSchedule rows for the member's DISBURSED loan plus an early-settlement panel showing loans.services.payoff_figure labeled principal-only (BR11); StatementsView and Excel/PDF download views (openpyxl/ReportLab) restricted to the signed-in member's own data.
    - portals/member/urls.py: dashboard/, apply/, schedule/, statements/, statements/excel/, statements/pdf/.
    - templates/portals/member/: dashboard.html, loan_apply.html, schedule.html, statements.html.
    - _Requirements: 11_

- [ ] 11. Final verification checkpoint
  - [ ] 11.1 Run system check, migrations, URL resolution, and smoke-render checks for all five portals
    - Run python manage.py check (expect 0 issues); python manage.py showmigrations (expect savings and loans migrations applied); verify every portal URL name reverses via manage.py shell reverse() calls; verify RoleRedirectView mapping for each of the five roles; run python manage.py test and report output.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1"] },
    { "id": 2, "tasks": ["3.1"] },
    { "id": 3, "tasks": ["4.1"] },
    { "id": 4, "tasks": ["5.1"] },
    { "id": 5, "tasks": ["6.1", "7.1", "8.1", "9.1", "10.1"] },
    { "id": 6, "tasks": ["11.1"] }
  ]
}
```
