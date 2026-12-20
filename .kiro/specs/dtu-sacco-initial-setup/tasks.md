# Implementation Plan: DTU SACCO Initial Setup and Phase 1 Models

## Overview

Scaffold the `dtu_sacco` Django 4.2 project with eight domain-isolated apps, implement the
Phase 1 data models (`User`, `Member`, `SystemConfiguration`, `AuditLog`), establish the
security baseline (RBAC, CSRF, password hashing), wire up URL namespaces and base templates,
write schema and data migrations, and cover all 20 correctness properties with Hypothesis
property-based tests and Django `TestCase` unit tests.

All monetary fields use `DecimalField`; all arithmetic uses Python `Decimal`. Business-rule
logic lives exclusively in `services.py` modules, never in views or models.

---

## Tasks

- [ ] 1. Scaffold Django project and all eight apps
  - [ ] 1.1 Create the `dtu_sacco` Django project using `django-admin startproject dtu_sacco`
    - Produces `manage.py`, `dtu_sacco/__init__.py`, `dtu_sacco/urls.py`, `dtu_sacco/wsgi.py`, `dtu_sacco/asgi.py`
    - _Requirements: 1.1_

  - [ ] 1.2 Create all eight Django apps: `accounts`, `core`, `savings`, `loans`, `governance`, `reports`, `notifications`, `chatbot`
    - Run `python manage.py startapp <name>` for each app
    - Create `apps.py`, `models.py`, `views.py`, `urls.py`, `admin.py`, `services.py` stubs in each app
    - Create `tests/__init__.py`, `tests/test_models.py`, `tests/test_services.py`, `tests/test_properties.py` in each app
    - _Requirements: 1.2_

  - [ ] 1.3 Create `requirements.txt` with pinned dependencies
    - Include `Django==4.2.*`, `python-decouple`, `reportlab`, `openpyxl`, `hypothesis`, `coverage`
    - _Requirements: 1.1, 1.4_

- [ ] 2. Configure split settings and environment variables
  - [ ] 2.1 Replace the default `settings.py` with a `settings/` package containing `__init__.py`, `base.py`, `development.py`, `production.py`
    - `base.py`: `INSTALLED_APPS` with all eight apps, `AUTH_USER_MODEL = 'accounts.User'`, middleware, templates, `DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'`, `CSRF` middleware enabled
    - `development.py`: SQLite `DATABASES`, `DEBUG = True`, console email backend
    - `production.py`: PostgreSQL/MySQL `DATABASES` from env vars, `DEBUG = False`, `ALLOWED_HOSTS`, `SECURE_SSL_REDIRECT = True`, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`
    - _Requirements: 1.1, 1.3, 7.1_

  - [ ] 2.2 Create `.env.example` listing all required environment variables
    - Include `DJANGO_SETTINGS_MODULE`, `SECRET_KEY`, `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `SMS_GATEWAY_URL`, `SMS_API_KEY`, `ALLOWED_HOSTS`
    - Add `.env` to `.gitignore`
    - Wire `python-decouple` into `base.py` to read `SECRET_KEY` and `DJANGO_SETTINGS_MODULE`
    - _Requirements: 1.4_

- [ ] 3. Implement the `accounts` app: User model, UserManager, signals
  - [ ] 3.1 Implement `accounts/models.py`: `Role` TextChoices, custom `User` model extending `AbstractBaseUser`
    - Fields: `username` (unique), `email` (unique), `role` (choices=Role.choices), `is_active` (default True), `is_staff` (default False), `date_joined` (auto_now_add, UTC), `last_login` (nullable)
    - `Meta`: `verbose_name = 'User'`, `ordering = ['username']`
    - `UserManager` with `create_user()` calling `set_password()` and `create_superuser()` setting `is_staff=True`, `role=MANAGER`
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

  - [ ] 3.2 Add pre-save and post-save signals in `accounts/models.py` to trigger `AuditLog` on `User` creation and role changes
    - `pre_save` stores previous `role` on the instance; `post_save` calls `core.services.audit_write()` with `action='USER_CREATED'` or `action='ROLE_CHANGED'`
    - _Requirements: 2.7_

  - [ ]* 3.3 Write unit tests for `User` model and `UserManager` in `accounts/tests/test_models.py`
    - Test: `date_joined` auto-set, `IntegrityError` on duplicate `username`/`email`, `create_superuser` sets `is_staff=True` and `role=MANAGER`
    - _Requirements: 2.1, 2.3, 2.4_

  - [ ]* 3.4 Write property test for Property 1 (User Role Validity) in `accounts/tests/test_properties.py`
    - **Property 1: User Role Validity Invariant**
    - **Validates: Requirements 2.2, 2.8**

  - [ ]* 3.5 Write property test for Property 2 (Password Hashing) in `accounts/tests/test_properties.py`
    - **Property 2: Password Hashing Invariant**
    - **Validates: Requirements 2.3, 7.3**

  - [ ]* 3.6 Write property test for Property 4 (User Creation and Role Change Trigger AuditLog) in `accounts/tests/test_properties.py`
    - **Property 4: User Creation and Role Change Trigger AuditLog**
    - **Validates: Requirements 2.7**

- [ ] 4. Implement `accounts/mixins.py`: `RoleRequiredMixin`
  - [ ] 4.1 Implement `RoleRequiredMixin(LoginRequiredMixin)` in `accounts/mixins.py`
    - `allowed_roles: list[str] = []`; `dispatch()` raises `PermissionDenied` (HTTP 403) when authenticated user's role is not in `allowed_roles`
    - _Requirements: 6.1, 6.2, 6.4_

  - [ ]* 4.2 Write unit tests for `RoleRequiredMixin` in `accounts/tests/test_models.py`
    - Test: unauthenticated request → 302 to login; wrong-role request → 403; correct-role request → 200
    - _Requirements: 6.1, 6.2, 6.3, 6.4_

  - [ ]* 4.3 Write property test for Property 14 (Unauthenticated Access Redirects to Login) in `accounts/tests/test_properties.py`
    - **Property 14: Unauthenticated Access Redirects to Login**
    - **Validates: Requirements 6.1, 6.3**

  - [ ]* 4.4 Write property test for Property 15 (Wrong-Role Access Returns HTTP 403) in `accounts/tests/test_properties.py`
    - **Property 15: Wrong-Role Access Returns HTTP 403**
    - **Validates: Requirements 6.2, 6.4**

- [ ] 5. Implement `core/constants.py` and the `AuditLog` model with immutability enforcement
  - [ ] 5.1 Create `core/constants.py` with all BR2/BR3/BR5/BR8 named constants
    - `COMPULSORY_SAVINGS_RATIO = Decimal('0.70')`, `COMPULSORY_SHARE_RATIO = Decimal('0.30')`, `LOAN_AMOUNT_MULTIPLIER = Decimal('6')`, `LOAN_TENOR_MIN_MONTHS = 12`, `LOAN_TENOR_MAX_MONTHS = 60`, `LOAN_MIN_MEMBERSHIP_MONTHS = 6`
    - _Requirements: 9.2_

  - [ ] 5.2 Implement `AuditLog` model in `core/models.py`
    - Fields: `user` (FK to `accounts.User`, nullable, on_delete=PROTECT), `timestamp` (auto_now_add, UTC), `action` (CharField 100), `model_name` (CharField 100), `object_id` (CharField 100), `old_value` (JSONField, null=True), `new_value` (JSONField, null=True), `ip_address` (CharField 45, null=True, blank=True)
    - Override `save()` to raise `ValueError` when `self.pk is not None`
    - Override `delete()` to raise `ValueError`
    - `Meta`: `ordering = ['-timestamp']`, indexes on `['model_name', 'object_id']` and `['user', 'timestamp']`
    - _Requirements: 5.1, 5.2, 5.4, 5.6_

  - [ ]* 5.3 Write unit tests for `AuditLog` immutability in `core/tests/test_models.py`
    - Test: inserting a new record succeeds; calling `save()` on an existing record raises `ValueError`; calling `delete()` raises `ValueError`
    - _Requirements: 5.2, 5.5_

  - [ ]* 5.4 Write property test for Property 13 (AuditLog Append-Only Invariant) in `core/tests/test_properties.py`
    - **Property 13: AuditLog Append-Only Invariant**
    - **Validates: Requirements 5.2, 5.5**

- [ ] 6. Implement `core/services.py`: `get_config()` and `audit_write()`
  - [ ] 6.1 Implement `get_config(key, cast=str)` in `core/services.py`
    - Reads from `SystemConfiguration` by key; raises `SystemConfiguration.DoesNotExist` if not found; applies `cast` to the string value
    - _Requirements: 4.3_

  - [ ] 6.2 Implement `audit_write(user, action, model_name, object_id, old_value, new_value, ip_address=None)` in `core/services.py`
    - Inserts a new `AuditLog` record; never raises on success; validates that `pk` is not set before inserting
    - _Requirements: 5.1, 5.3_

  - [ ]* 6.3 Write unit tests for `get_config()` and `audit_write()` in `core/tests/test_services.py`
    - Test: `get_config` returns correct cast value; raises `DoesNotExist` for unknown key; `audit_write` creates exactly one record with correct fields
    - _Requirements: 4.3, 5.1_

- [ ] 7. Implement `SystemConfiguration` model and validators
  - [ ] 7.1 Implement `SystemConfiguration` model in `core/models.py`
    - Fields: `key` (CharField 100, unique), `value` (CharField 500), `description` (TextField), `updated_by` (FK to `accounts.User`, on_delete=PROTECT), `updated_at` (auto_now=True)
    - `clean()` validator: when `key='loan_ceiling'`, reject `Decimal(value) <= 0`; when `key='voluntary_savings_interest_rate'`, reject values outside `[0, 100]`
    - `post_save` signal calls `audit_write()` capturing old and new value
    - `Meta`: `ordering = ['key']`
    - _Requirements: 4.1, 4.5, 4.6, 4.7, 4.8_

  - [ ]* 7.2 Write unit tests for `SystemConfiguration` model in `core/tests/test_models.py`
    - Test: `loan_ceiling <= 0` raises `ValidationError`; `voluntary_savings_interest_rate` outside `[0, 100]` raises `ValidationError`; valid values save without error
    - _Requirements: 4.6, 4.7_

  - [ ]* 7.3 Write property test for Property 9 (Non-MANAGER Cannot Mutate SystemConfiguration) in `core/tests/test_properties.py`
    - **Property 9: Non-MANAGER Cannot Mutate SystemConfiguration**
    - **Validates: Requirements 4.4**

  - [ ]* 7.4 Write property test for Property 10 (SystemConfiguration Update Triggers AuditLog) in `core/tests/test_properties.py`
    - **Property 10: SystemConfiguration Update Triggers AuditLog**
    - **Validates: Requirements 4.5**

  - [ ]* 7.5 Write property test for Property 11 (loan_ceiling Is Always Positive) in `core/tests/test_properties.py`
    - **Property 11: loan_ceiling Is Always Positive**
    - **Validates: Requirements 4.6**

  - [ ]* 7.6 Write property test for Property 12 (voluntary_savings_interest_rate Is Within [0, 100]) in `core/tests/test_properties.py`
    - **Property 12: voluntary_savings_interest_rate Is Within [0, 100]**
    - **Validates: Requirements 4.7**

- [ ] 8. Implement the `Member` model, `months_active` property, and signals
  - [ ] 8.1 Implement `Member` model in `core/models.py`
    - Fields (all as specified in design): `user` (OneToOneField to `accounts.User`, on_delete=CASCADE), `employee_id` (unique), `full_name`, `national_id` (unique), `gender` (choices), `marital_status` (choices), `phone_number`, `department`, `job_title`, `gross_salary` (DecimalField max_digits=15 decimal_places=2), `date_joined_cooperative` (DateField), `date_left` (nullable DateField), `status` (choices: ACTIVE/INACTIVE/EXITED), `is_permanent_employee` (BooleanField, default=False)
    - `Meta`: `ordering = ['date_joined_cooperative']`, `UniqueConstraint` on `user` where `status='ACTIVE'`
    - _Requirements: 3.1, 3.2, 3.5, 3.8_

  - [ ] 8.2 Add `months_active` computed property to `Member`
    - Returns the number of complete calendar months between `date_joined_cooperative` and today (or `date_left`); result is always `>= 0`
    - _Requirements: 3.3, 3.4_

  - [ ] 8.3 Add `clean()` method to `Member` for BR1 enforcement
    - If `is_permanent_employee is False` and `status == 'ACTIVE'`: raise `ValidationError` citing BR1
    - Service layer calls `full_clean()` before `save()`
    - _Requirements: 3.6, 9.1_

  - [ ] 8.4 Add `post_save` signal in `core/models.py` to call `audit_write()` on `Member` creation and status changes
    - `action='MEMBER_CREATED'` on creation; `action='MEMBER_STATUS_CHANGED'` on status change with old and new status values
    - _Requirements: 3.7_

  - [ ]* 8.5 Write unit tests for `Member` model in `core/tests/test_models.py`
    - Test: `IntegrityError` on duplicate `employee_id`/`national_id`; BR1 `ValidationError` when `is_permanent_employee=False` and `status=ACTIVE`; `months_active` returns 0 for future `date_joined`
    - _Requirements: 3.1, 3.4, 3.6_

  - [ ]* 8.6 Write property test for Property 5 (Member gross_salary Decimal Round-Trip) in `core/tests/test_properties.py`
    - **Property 5: Member gross_salary Decimal Round-Trip**
    - **Validates: Requirements 3.2, 8.1, 8.2**

  - [ ]* 8.7 Write property test for Property 6 (months_active Correctness and Non-Negativity) in `core/tests/test_properties.py`
    - **Property 6: months_active Correctness and Non-Negativity**
    - **Validates: Requirements 3.3, 3.4**

  - [ ]* 8.8 Write property test for Property 7 (BR1 — Non-Permanent Member Cannot Be ACTIVE) in `core/tests/test_properties.py`
    - **Property 7: BR1 — Non-Permanent Member Cannot Be ACTIVE**
    - **Validates: Requirements 3.6, 9.1**

  - [ ]* 8.9 Write property test for Property 8 (Member Creation and Status Change Trigger AuditLog) in `core/tests/test_properties.py`
    - **Property 8: Member Creation and Status Change Trigger AuditLog**
    - **Validates: Requirements 3.7**

- [ ] 9. Implement `loans/services.py`: `calculate_max_loan_amount()`
  - [ ] 9.1 Implement `calculate_max_loan_amount(member)` in `loans/services.py`
    - Returns `min(LOAN_AMOUNT_MULTIPLIER × (voluntary_savings_balance + share_capital_balance), loan_ceiling)` using `Decimal`; raises `ValueError` if member is not `ACTIVE`
    - Reads `loan_ceiling` from `SystemConfiguration` via `get_config('loan_ceiling', cast=Decimal)`
    - _Requirements: 9.3, 9.4_

  - [ ] 9.2 Add BR5 and BR8 validation helpers in `loans/services.py`
    - `validate_loan_tenor(months)`: raises `ValidationError` if `months < 12` or `months > 60`
    - `validate_loan_eligibility(member)`: raises `ValidationError` citing BR8 if `member.months_active < LOAN_MIN_MEMBERSHIP_MONTHS`
    - _Requirements: 9.5, 9.6_

  - [ ]* 9.3 Write unit tests for `loans/services.py` in `loans/tests/test_services.py`
    - Test: `calculate_max_loan_amount` respects ceiling cap; raises `ValueError` for inactive member; `validate_loan_tenor` accepts 12 and 60, rejects 11 and 61; `validate_loan_eligibility` rejects member with `months_active < 6`
    - _Requirements: 9.3, 9.4, 9.5, 9.6_

  - [ ]* 9.4 Write property test for Property 18 (calculate_max_loan_amount Formula and Ceiling Cap) in `loans/tests/test_properties.py`
    - **Property 18: calculate_max_loan_amount Formula and Ceiling Cap**
    - **Validates: Requirements 9.3, 9.4**

  - [ ]* 9.5 Write property test for Property 19 (BR5 — Loan Tenor Must Be Within [12, 60] Months) in `loans/tests/test_properties.py`
    - **Property 19: BR5 — Loan Tenor Must Be Within [12, 60] Months**
    - **Validates: Requirements 9.5**

  - [ ]* 9.6 Write property test for Property 20 (BR8 — Minimum Membership Duration Gate) in `loans/tests/test_properties.py`
    - **Property 20: BR8 — Minimum Membership Duration Gate**
    - **Validates: Requirements 9.6**

- [ ] 10. Write and run schema and data migrations
  - [ ] 10.1 Generate and review `accounts/migrations/0001_initial.py` for the `User` table
    - Run `python manage.py makemigrations accounts`; verify field types, `unique=True` constraints, and `ordering`
    - _Requirements: 1.6, 2.1_

  - [ ] 10.2 Generate and review `core/migrations/0001_initial.py` for `Member`, `SystemConfiguration`, and `AuditLog` tables
    - Run `python manage.py makemigrations core`; verify `DecimalField` precision, `JSONField`, indexes, and `UniqueConstraint`
    - _Requirements: 1.6, 3.1, 4.1, 5.1_

  - [ ] 10.3 Write `core/migrations/0002_seed_system_configuration.py` data migration
    - Insert four seed records: `loan_interest_rate=10.00`, `voluntary_savings_interest_rate=7.00`, `loan_ceiling=300000.00`, `dividend_distribution_enabled=True`
    - Implement both `seed_configs` and `reverse_seed` functions; use `get_or_create` for idempotency
    - _Requirements: 4.2_

  - [ ]* 10.4 Write unit tests verifying seed migration values in `core/tests/test_models.py`
    - Test: after migrations run, `get_config('loan_ceiling', cast=Decimal)` returns `Decimal('300000.00')`; all four keys are present
    - _Requirements: 4.2, 4.3_

- [ ] 11. Checkpoint — Verify migrations and core models
  - Run `python manage.py migrate` and confirm it completes without errors; run `python manage.py test accounts core` to ensure all model and service tests pass. Ask the user if any issues arise.

- [ ] 12. Set up URL namespaces, portal packages, and accounts URLs
  - [ ] 12.1 Create the `portals/` directory with sub-packages for each role: `portals/manager/`, `portals/accountant/`, `portals/cashier/`, `portals/loan_committee/`, `portals/member/`
    - Each sub-package contains `__init__.py` and a `urls.py` stub with `app_name` set
    - _Requirements: 6.5_

  - [ ] 12.2 Wire all URL namespaces into `dtu_sacco/urls.py`
    - Include `accounts.urls` (namespace `accounts`), all five portal namespaces, and a root redirect to `accounts:login`
    - _Requirements: 6.5_

  - [ ] 12.3 Implement `accounts/urls.py` with login and logout URL patterns
    - Use Django's built-in `LoginView` and `LogoutView`, wired to `accounts/login.html` template
    - _Requirements: 6.1, 6.3_

- [ ] 13. Implement base templates and security-required HTML
  - [ ] 13.1 Create `templates/base.html` with Bootstrap 5 CDN, `{% csrf_token %}` macro block, and block structure
    - _Requirements: 7.1_

  - [ ] 13.2 Create `templates/403.html` for `PermissionDenied` responses
    - _Requirements: 6.4_

  - [ ] 13.3 Create `templates/accounts/login.html` extending `base.html` with CSRF-protected login form
    - _Requirements: 7.1, 7.4_

  - [ ] 13.4 Create stub portal dashboard templates for each role under `templates/portals/<role>/dashboard.html`
    - Minimal HTML extending `base.html`; apply appropriate `RoleRequiredMixin` in each portal view
    - _Requirements: 6.5_

  - [ ]* 13.5 Write unit test for CSRF enforcement in `accounts/tests/test_models.py`
    - Test: POST to login endpoint without CSRF token returns HTTP 403
    - _Requirements: 7.4_

- [ ] 14. Add financial data integrity property tests
  - [ ]* 14.1 Write property test for Property 3 (Non-MANAGER Role-Change Rejection) in `accounts/tests/test_properties.py`
    - **Property 3: Non-MANAGER Role-Change Rejection**
    - **Validates: Requirements 2.6**

  - [ ]* 14.2 Write property test for Property 16 (Monetary Results Are Rounded Using ROUND_HALF_UP to 2 dp) in `core/tests/test_properties.py`
    - **Property 16: Monetary Results Are Rounded Using ROUND_HALF_UP to 2 dp**
    - **Validates: Requirements 8.3**

  - [ ]* 14.3 Write property test for Property 17 (Invalid Monetary Values Are Rejected) in `core/tests/test_properties.py`
    - **Property 17: Invalid Monetary Values Are Rejected**
    - **Validates: Requirements 8.4**

- [ ] 15. Final checkpoint — Run full test suite
  - Run `python manage.py test` from the project root with `coverage run manage.py test && coverage report -m`. Ensure all property tests use `@settings(max_examples=100)` and include the feature tag comment. Ask the user if any test failures arise.

---

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP; core implementation tasks are mandatory.
- Each task references specific requirements from `requirements.md` for traceability.
- Property tests align 1-to-1 with the 20 correctness properties in `design.md`; each test file must include the tag comment `# Feature: dtu-sacco-initial-setup, Property N: <title>`.
- Financial amounts must always use `DecimalField` and Python `Decimal`; `float` is forbidden throughout.
- All service-layer functions must call `full_clean()` before `save()` to enforce model-level validators.
- The data migration `0002_seed_system_configuration` depends on `accounts` migration `0001_initial` having run first; order migrations accordingly.
- Never hard-code BR2/BR3/BR5/BR8 numeric literals outside `core/constants.py`.
- Run `python manage.py test --keepdb` during development for faster iteration; use `python manage.py test` (full rebuild) before committing.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["3.1", "5.1"] },
    { "id": 3, "tasks": ["3.2", "5.2", "5.3", "5.4"] },
    { "id": 4, "tasks": ["3.3", "3.4", "3.5", "3.6", "4.1", "6.1", "6.2"] },
    { "id": 5, "tasks": ["4.2", "4.3", "4.4", "6.3", "7.1"] },
    { "id": 6, "tasks": ["7.2", "7.3", "7.4", "7.5", "7.6", "8.1"] },
    { "id": 7, "tasks": ["8.2", "8.3", "8.4"] },
    { "id": 8, "tasks": ["8.5", "8.6", "8.7", "8.8", "8.9", "9.1"] },
    { "id": 9, "tasks": ["9.2", "10.1"] },
    { "id": 10, "tasks": ["9.3", "9.4", "9.5", "9.6", "10.2"] },
    { "id": 11, "tasks": ["10.3"] },
    { "id": 12, "tasks": ["10.4", "12.1"] },
    { "id": 13, "tasks": ["12.2", "12.3"] },
    { "id": 14, "tasks": ["13.1", "13.2", "13.3"] },
    { "id": 15, "tasks": ["13.4", "14.1"] },
    { "id": 16, "tasks": ["13.5", "14.2", "14.3"] }
  ]
}
```
