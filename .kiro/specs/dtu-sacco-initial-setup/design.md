# Design Document

## Overview

The DTU SACCO Saving and Loan Management System (SLMS) is a Django 4.2 LTS web application
serving 609 permanent Debre Tabor University employees. Phase 1 covers:

- Scaffolding the `dtu_sacco` project with eight domain-isolated Django apps.
- Defining the Phase 1 database models: `User`, `Member`, `SystemConfiguration`, and `AuditLog`.
- Establishing the security baseline (RBAC, CSRF, XSS, password hashing) and financial data
  integrity rules (all money as `DecimalField`, arithmetic via Python `Decimal`, `ROUND_HALF_UP`).
- Laying the service-layer, URL-namespace, migration, and testing foundations that every
  subsequent phase depends on.

The system enforces fourteen non-negotiable business rules (BR1–BR14). Phase 1 directly
encodes BR1 (permanent employees only), BR2 split constants (70/30), BR3 loan multiplier,
BR4 loan ceiling, BR5 tenor range, and BR8 membership duration gate.

---

## Architecture

### High-Level Component View

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Django Application                           │
│                                                                     │
│  ┌────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────┐ │
│  │  accounts  │  │     core     │  │    savings   │  │  loans   │ │
│  │  User RBAC │  │ Member/Cfg/  │  │ Ledgers/     │  │ Apps/    │ │
│  │  Auth      │  │ AuditLog     │  │ Payroll      │  │ Queue    │ │
│  └────────────┘  └──────────────┘  └──────────────┘  └──────────┘ │
│                                                                     │
│  ┌────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────┐ │
│  │ governance │  │   reports    │  │notifications │  │ chatbot  │ │
│  │ Dividends/ │  │ PDF/Excel    │  │ SMS triggers │  │ FAQ bot  │ │
│  │ CBE cheque │  │ Audit views  │  │ Delivery log │  │ Member   │ │
│  └────────────┘  └──────────────┘  └──────────────┘  └──────────┘ │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │  Shared: settings/, templates/, static/, media/             │   │
│  └─────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
         │                                     │
   ┌─────▼──────┐                       ┌──────▼──────┐
   │  SQLite 3  │  (dev)                │ PostgreSQL  │  (prod)
   └────────────┘                       └─────────────┘
```

### Layered Architecture

Each app follows the same internal layer pattern:

```
views.py        → HTTP handling, role guards, form validation
services.py     → all business logic (the only place BR* are enforced)
models.py       → schema, field constraints, model-level validators
admin.py        → Django admin registration
tests/          → unit tests (TestCase) + property-based tests (Hypothesis)
migrations/     → auto-generated schema migrations + hand-written data migrations
```

**Design decision**: business logic lives exclusively in `services.py`. Views delegate to
services; models enforce field-level constraints and invariants only. This keeps views thin,
makes services unit-testable without HTTP overhead, and prevents duplicate rule enforcement.

---

## Components and Interfaces

### 1. Project Directory Layout

```
dtu_sacco/                          ← project root (git repo root)
├── manage.py
├── requirements.txt
├── .env.example                    ← template for required env vars
├── dtu_sacco/                      ← Django project package
│   ├── __init__.py
│   ├── settings/
│   │   ├── __init__.py             ← imports from base + env-selected split
│   │   ├── base.py                 ← shared settings (INSTALLED_APPS, etc.)
│   │   ├── development.py          ← SQLite, DEBUG=True, console email
│   │   └── production.py           ← PostgreSQL/MySQL, DEBUG=False, HTTPS
│   ├── urls.py                     ← root URLconf, includes each app namespace
│   ├── wsgi.py
│   └── asgi.py
├── accounts/
│   ├── models.py                   ← User, UserManager
│   ├── mixins.py                   ← RoleRequiredMixin
│   ├── views.py                    ← login, logout, role-portal router
│   ├── services.py
│   ├── admin.py
│   ├── apps.py
│   ├── urls.py                     ← app_name = 'accounts'
│   ├── migrations/
│   └── tests/
│       ├── __init__.py
│       ├── test_models.py
│       └── test_properties.py
├── core/
│   ├── models.py                   ← Member, SystemConfiguration, AuditLog
│   ├── services.py                 ← get_config(), audit_write()
│   ├── constants.py                ← BR2 split ratios as named constants
│   ├── validators.py               ← reusable model validators
│   ├── admin.py
│   ├── apps.py
│   ├── urls.py
│   ├── migrations/
│   │   ├── 0001_initial.py
│   │   └── 0002_seed_system_configuration.py  ← data migration
│   └── tests/
│       ├── __init__.py
│       ├── test_models.py
│       └── test_properties.py
├── savings/
├── loans/
│   └── services.py                 ← calculate_max_loan_amount()
├── governance/
├── reports/
├── notifications/
├── chatbot/
├── templates/
│   ├── base.html
│   ├── accounts/
│   └── portals/
│       ├── manager/
│       ├── accountant/
│       ├── cashier/
│       ├── loan_committee/
│       └── member/
└── static/
    ├── css/
    └── js/
```

### 2. Settings Split

`DJANGO_SETTINGS_MODULE` selects the environment:

| Environment variable value | File loaded |
|---------------------------|-------------|
| `dtu_sacco.settings.development` | `settings/development.py` (default) |
| `dtu_sacco.settings.production`  | `settings/production.py` |

`base.py` defines `INSTALLED_APPS`, `AUTH_USER_MODEL = 'accounts.User'`, middleware,
templates, and `DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'`.

`development.py` overrides: `DATABASES` to SQLite, `DEBUG = True`, `EMAIL_BACKEND` to console.

`production.py` overrides: `DATABASES` from env vars, `DEBUG = False`, `ALLOWED_HOSTS`,
`SECURE_SSL_REDIRECT = True`, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`.

### 3. URL Namespace Plan

```python
# dtu_sacco/urls.py
urlpatterns = [
    path('admin/',        admin.site.urls),
    path('accounts/',     include('accounts.urls',    namespace='accounts')),
    path('manager/',      include('portals.manager.urls',        namespace='manager')),
    path('accountant/',   include('portals.accountant.urls',     namespace='accountant')),
    path('cashier/',      include('portals.cashier.urls',        namespace='cashier')),
    path('committee/',    include('portals.loan_committee.urls',  namespace='committee')),
    path('member/',       include('portals.member.urls',          namespace='member')),
    path('',              RedirectView.as_view(pattern_name='accounts:login')),
]
```

Each portal namespace's root URLconf applies `RoleRequiredMixin` at the view level (see
§ Components — RoleRequiredMixin). The five portal packages live under a `portals/`
directory to keep role-specific views separate from app logic.

### 4. RoleRequiredMixin

```python
# accounts/mixins.py
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

class RoleRequiredMixin(LoginRequiredMixin):
    """
    Class-based view mixin that restricts access to users whose role
    is in `allowed_roles`.  Unauthenticated requests are redirected to
    the login URL (via LoginRequiredMixin).  Authenticated users whose
    role is not in the allowed set receive HTTP 403.

    Usage:
        class MyView(RoleRequiredMixin, View):
            allowed_roles = ['MANAGER', 'ACCOUNTANT']
    """
    allowed_roles: list[str] = []

    def dispatch(self, request, *args, **kwargs):
        # LoginRequiredMixin handles the unauthenticated case first.
        response = super().dispatch(request, *args, **kwargs)
        # If super() already redirected (unauthenticated), return as-is.
        if response.status_code == 302:
            return response
        if request.user.role not in self.allowed_roles:
            raise PermissionDenied
        return response
```

**Design decision**: inherit from `LoginRequiredMixin` so the mixin chain never needs both
mixins listed separately; the redirect-to-login behaviour is implicit.

### 5. Service Layer Contracts

#### `core/services.py`

```python
def get_config(key: str, cast=str) -> Any:
    """
    Read a SystemConfiguration value by key.  Raises KeyError if not found.
    `cast` converts the string value (e.g. Decimal, bool).
    Results are NOT cached — always reads from DB for correctness.
    """

def audit_write(
    user,
    action: str,
    model_name: str,
    object_id: str,
    old_value: dict,
    new_value: dict,
    ip_address: str | None = None,
) -> None:
    """
    Insert an AuditLog record.  Never raises on success.
    Called from every service function that mutates financial or
    membership data.  Must never be called with an existing AuditLog pk.
    """
```

#### `loans/services.py`

```python
def calculate_max_loan_amount(member) -> Decimal:
    """
    Returns min(6 × (voluntary_savings_balance + share_capital_balance),
                loan_ceiling_from_SystemConfiguration).
    All arithmetic uses Decimal.  Raises ValueError if member is not ACTIVE.
    Implements BR3 and BR4.
    """
```

---

## Data Models

### Entity-Relationship Overview

```
accounts.User ──(OneToOne)── core.Member
     │
     └──(FK)── core.AuditLog.user
     └──(FK)── core.SystemConfiguration.updated_by
```

### Model: `accounts.User`

**Purpose**: Custom authentication model replacing Django's default `User`. Every system
actor (Manager, Accountant, Cashier, Loan Committee member, cooperative Member) has exactly
one `User` record.

| Field | Type | Constraints / Notes |
|-------|------|---------------------|
| `id` | `BigAutoField` | PK (default) |
| `username` | `CharField(150)` | `unique=True` |
| `email` | `EmailField(254)` | `unique=True` |
| `password` | internal (hashed) | PBKDF2 or bcrypt — set via `set_password()` |
| `role` | `CharField(20)` | `choices=Role.choices`, not null |
| `is_active` | `BooleanField` | default `True` |
| `is_staff` | `BooleanField` | default `False` (Django admin access) |
| `date_joined` | `DateTimeField` | `auto_now_add=True`, UTC |
| `last_login` | `DateTimeField` | nullable; updated by Django auth |

**Role choices** (defined as `TextChoices` inner class):

```python
class Role(models.TextChoices):
    MANAGER        = 'MANAGER',        'Manager'
    ACCOUNTANT     = 'ACCOUNTANT',     'Accountant'
    CASHIER        = 'CASHIER',        'Cashier'
    LOAN_COMMITTEE = 'LOAN_COMMITTEE', 'Loan Committee'
    MEMBER         = 'MEMBER',         'Member'
```

**`UserManager`** extends `BaseUserManager`:
- `create_user(username, email, password, role, **extra)` — calls `set_password()`, saves.
- `create_superuser(...)` — sets `is_staff=True`, role=`MANAGER`.

**Signals / AuditLog hook**: a `post_save` signal in `accounts/models.py` calls
`audit_write()` when `created=True` or when `role` has changed (detected by comparing
`instance.role` to the pre-save value stored via `pre_save` signal or `update_fields`).

**Meta**:
```python
class Meta:
    verbose_name = 'User'
    ordering = ['username']
```

### Model: `core.Member`

**Purpose**: Cooperative membership record for a DTU employee. One `Member` per `User`.
Encodes eligibility data used by savings and loan calculations.

| Field | Type | Constraints / Notes |
|-------|------|---------------------|
| `id` | `BigAutoField` | PK |
| `user` | `OneToOneField('accounts.User')` | `on_delete=CASCADE` |
| `employee_id` | `CharField(30)` | `unique=True` |
| `full_name` | `CharField(200)` | |
| `national_id` | `CharField(50)` | `unique=True` |
| `gender` | `CharField(10)` | choices: `MALE`, `FEMALE` |
| `marital_status` | `CharField(15)` | choices: `SINGLE`, `MARRIED`, `DIVORCED`, `WIDOWED` |
| `phone_number` | `CharField(20)` | |
| `department` | `CharField(100)` | |
| `job_title` | `CharField(100)` | |
| `gross_salary` | `DecimalField(max_digits=15, decimal_places=2)` | must use `Decimal`, never `float` |
| `date_joined_cooperative` | `DateField` | |
| `date_left` | `DateField` | `null=True`, `blank=True` |
| `status` | `CharField(10)` | choices: `ACTIVE`, `INACTIVE`, `EXITED` |
| `is_permanent_employee` | `BooleanField` | default `False` |

**Computed property `months_active`**:

```python
@property
def months_active(self) -> int:
    """
    Returns the number of complete calendar months between
    date_joined_cooperative and today (or date_left if set).
    Result is always >= 0 (invariant).
    """
    end = self.date_left or date.today()
    # Ensure end >= start (guards against future date_joined edge cases)
    if end < self.date_joined_cooperative:
        return 0
    years = end.year - self.date_joined_cooperative.year
    months = end.month - self.date_joined_cooperative.month
    total = years * 12 + months
    # Subtract 1 if the day-of-month hasn't been reached yet this month
    if end.day < self.date_joined_cooperative.day:
        total -= 1
    return max(0, total)
```

**Model-level validation** (`clean()` method):
- If `is_permanent_employee` is `False` and `status == 'ACTIVE'`: raise `ValidationError`
  citing BR1.
- Enforced in the service layer before `save()` by calling `full_clean()`.

**`post_save` signal**: calls `audit_write()` on creation or `status` change.

**Meta**:
```python
class Meta:
    ordering = ['date_joined_cooperative']
    verbose_name = 'Member'
    constraints = [
        # Prevent two ACTIVE records for the same User (belt-and-suspenders;
        # the OneToOneField already guarantees uniqueness per User).
        models.UniqueConstraint(
            fields=['user'],
            condition=models.Q(status='ACTIVE'),
            name='unique_active_member_per_user',
        )
    ]
```

### Model: `core.SystemConfiguration`

**Purpose**: Key-value store for configurable financial parameters. The only writable path
is through the Manager portal, enforced by `RoleRequiredMixin(allowed_roles=['MANAGER'])`.

| Field | Type | Constraints / Notes |
|-------|------|---------------------|
| `id` | `BigAutoField` | PK |
| `key` | `CharField(100)` | `unique=True` |
| `value` | `CharField(500)` | stored as string; callers use `get_config(key, cast=Decimal)` |
| `description` | `TextField` | human-readable explanation |
| `updated_by` | `ForeignKey('accounts.User')` | `on_delete=PROTECT` |
| `updated_at` | `DateTimeField` | `auto_now=True` |

**`get_config()` helper** (in `core/services.py`):

```python
from decimal import Decimal
from core.models import SystemConfiguration

def get_config(key: str, cast=str):
    obj = SystemConfiguration.objects.get(key=key)   # raises KeyError -> DoesNotExist
    return cast(obj.value)
```

Usage throughout the codebase:
```python
ceiling = get_config('loan_ceiling', cast=Decimal)
rate    = get_config('loan_interest_rate', cast=Decimal)
enabled = get_config('dividend_distribution_enabled', cast=lambda v: v.lower() == 'true')
```

**`post_save` signal**: calls `audit_write()` capturing `old_value` and `new_value`.

**Data migration** (`0002_seed_system_configuration.py`) inserts four records on first
deployment (see § Database Migration Plan).

**Meta**:
```python
class Meta:
    ordering = ['key']
    verbose_name = 'System Configuration'
```

### Model: `core.AuditLog`

**Purpose**: Immutable event ledger. Every financial posting, loan decision, and
configuration change produces one record. No record may ever be updated or deleted.

| Field | Type | Constraints / Notes |
|-------|------|---------------------|
| `id` | `BigAutoField` | PK |
| `user` | `ForeignKey('accounts.User')` | `null=True`, `on_delete=PROTECT` (null for system events) |
| `timestamp` | `DateTimeField` | `auto_now_add=True`; caller-supplied value is ignored |
| `action` | `CharField(100)` | e.g. `'USER_CREATED'`, `'ROLE_CHANGED'`, `'CONFIG_UPDATED'` |
| `model_name` | `CharField(100)` | e.g. `'User'`, `'Member'`, `'SystemConfiguration'` |
| `object_id` | `CharField(100)` | string PK of the affected object |
| `old_value` | `JSONField` | `null=True`; previous state snapshot |
| `new_value` | `JSONField` | `null=True`; new state snapshot |
| `ip_address` | `CharField(45)` | `null=True`, `blank=True`; IPv4 or IPv6 |

**Append-only enforcement**:

```python
class AuditLog(models.Model):
    # ... fields ...

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError(
                "AuditLog records are immutable. "
                "Updates to existing records are forbidden."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(
            "AuditLog records are immutable. "
            "Deletion is forbidden."
        )
```

No Django admin `delete` permission is registered for `AuditLog`
(`has_delete_permission` returns `False` in `AuditLogAdmin`).

**Meta**:
```python
class Meta:
    ordering = ['-timestamp']
    verbose_name = 'Audit Log'
    indexes = [
        models.Index(fields=['model_name', 'object_id']),
        models.Index(fields=['user', 'timestamp']),
    ]
```

### Model: `core` Constants

Business-rule constants that must never be scattered as literals (BR2):

```python
# core/constants.py
from decimal import Decimal

# BR2: compulsory deduction split
COMPULSORY_SAVINGS_RATIO    = Decimal('0.70')   # 70% to regular savings
COMPULSORY_SHARE_RATIO      = Decimal('0.30')   # 30% to share capital

# BR3: loan multiplier
LOAN_AMOUNT_MULTIPLIER      = Decimal('6')

# BR5: tenor bounds (months)
LOAN_TENOR_MIN_MONTHS       = 12
LOAN_TENOR_MAX_MONTHS       = 60

# BR8: minimum membership months before loan application
LOAN_MIN_MEMBERSHIP_MONTHS  = 6
```

---

## Database Migration Plan

### Migration Sequence

| App | File | Type | Description |
|-----|------|------|-------------|
| `accounts` | `0001_initial.py` | Schema | Create `User` table |
| `core` | `0001_initial.py` | Schema | Create `Member`, `SystemConfiguration`, `AuditLog` tables |
| `core` | `0002_seed_system_configuration.py` | Data | Insert four seed `SystemConfiguration` records |

### Data Migration Content (`0002_seed_system_configuration.py`)

```python
from django.db import migrations

SEED_CONFIGS = [
    {
        'key': 'loan_interest_rate',
        'value': '10.00',
        'description': 'Annual loan interest rate (percent)',
    },
    {
        'key': 'voluntary_savings_interest_rate',
        'value': '7.00',
        'description': 'Annual voluntary savings interest rate (percent)',
    },
    {
        'key': 'loan_ceiling',
        'value': '300000.00',
        'description': 'Maximum single loan amount in ETB',
    },
    {
        'key': 'dividend_distribution_enabled',
        'value': 'True',
        'description': 'Gates the annual dividend allocation workflow',
    },
]

def seed_configs(apps, schema_editor):
    SystemConfiguration = apps.get_model('core', 'SystemConfiguration')
    User = apps.get_model('accounts', 'User')
    # Data migrations cannot rely on a live User, so updated_by is set to
    # the first superuser if one exists, otherwise left with a placeholder.
    # In practice, run this migration after the first Manager user is created.
    system_user = User.objects.filter(is_staff=True).first()
    for cfg in SEED_CONFIGS:
        SystemConfiguration.objects.get_or_create(
            key=cfg['key'],
            defaults={**cfg, 'updated_by': system_user},
        )

def reverse_seed(apps, schema_editor):
    SystemConfiguration = apps.get_model('core', 'SystemConfiguration')
    for cfg in SEED_CONFIGS:
        SystemConfiguration.objects.filter(key=cfg['key']).delete()

class Migration(migrations.Migration):
    dependencies = [('core', '0001_initial')]
    operations = [migrations.RunPython(seed_configs, reverse_seed)]
```

---

## Environment Variable Configuration Plan

All secrets and environment-specific values are stored in a `.env` file (loaded by
`python-decouple` or `django-environ`). The `.env` file is git-ignored; `.env.example`
is committed.

| Variable | Required | Example Value | Used In |
|----------|----------|---------------|---------|
| `DJANGO_SETTINGS_MODULE` | Yes | `dtu_sacco.settings.development` | `manage.py`, `wsgi.py` |
| `SECRET_KEY` | Yes | `<50-char random string>` | `base.py` |
| `DB_ENGINE` | Prod only | `django.db.backends.postgresql` | `production.py` |
| `DB_NAME` | Prod only | `dtu_sacco_prod` | `production.py` |
| `DB_USER` | Prod only | `sacco_app` | `production.py` |
| `DB_PASSWORD` | Prod only | `<password>` | `production.py` |
| `DB_HOST` | Prod only | `localhost` | `production.py` |
| `DB_PORT` | Prod only | `5432` | `production.py` |
| `SMS_GATEWAY_URL` | Yes (prod) | `https://sms.example.com/send` | `notifications/services.py` |
| `SMS_API_KEY` | Yes (prod) | `<api-key>` | `notifications/services.py` |
| `ALLOWED_HOSTS` | Prod only | `sacco.dtu.edu.et` | `production.py` |

---

## Error Handling

### Validation Errors

All service functions raise `django.core.exceptions.ValidationError` for business-rule
violations (BR1, BR5, BR8). Views catch `ValidationError` and render the form with error
messages; they never propagate the exception to the browser as a 500.

### Monetary Computation Errors

`calculate_max_loan_amount()` raises `ValueError` if the member is not `ACTIVE` or if
`loan_ceiling` cannot be parsed as `Decimal`. Division operations (e.g., amortization in
later phases) must guard against zero divisors before performing division.

### AuditLog Immutability Errors

`AuditLog.save()` and `AuditLog.delete()` raise `ValueError` for in-place mutations.
No view should catch this — it represents a programming error, not a user error, and
should surface as a 500 so it is visible in logs and monitoring.

### Database Integrity Errors

`django.db.IntegrityError` from unique-constraint violations (duplicate `username`,
`email`, `employee_id`) is caught in service functions and re-raised as `ValidationError`
with a user-readable message.

### CSRF and Permission Errors

Django's `CsrfViewMiddleware` returns HTTP 403 automatically for missing/invalid tokens.
`RoleRequiredMixin` raises `PermissionDenied`, which Django maps to HTTP 403 via the
default 403 handler. Both cases render `templates/403.html`.

---


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

---

### Property 1: User Role Validity Invariant

*For any* `User` record created through the standard creation path (`UserManager.create_user`),
the `role` field must be one of the five valid choices:
`MANAGER`, `ACCOUNTANT`, `CASHIER`, `LOAN_COMMITTEE`, or `MEMBER`.
Attempts to create a `User` with any other role value must be rejected.

**Validates: Requirements 2.2, 2.8**

---

### Property 2: Password Hashing Invariant

*For any* plaintext password string supplied to `create_user()`, the value stored in the
`password` field must not equal the plaintext string, and must start with a valid Django
hash algorithm prefix (`pbkdf2_sha256$` or `bcrypt$`).

**Validates: Requirements 2.3, 7.3**

---

### Property 3: Non-MANAGER Role-Change Rejection

*For any* authenticated `User` whose role is `ACCOUNTANT`, `CASHIER`, `LOAN_COMMITTEE`, or
`MEMBER`, any attempt to change another `User`'s `role` through the system must return an
authorization error; the target user's role must remain unchanged.

**Validates: Requirements 2.6**

---

### Property 4: User Creation and Role Change Trigger AuditLog

*For any* valid `User` data passed to `create_user()`, exactly one `AuditLog` record with
`action='USER_CREATED'` must be written. *For any* valid role-change operation on an existing
`User`, exactly one `AuditLog` record with `action='ROLE_CHANGED'` must be written, capturing
`old_value` and `new_value` as JSON.

**Validates: Requirements 2.7**

---

### Property 5: Member gross_salary Decimal Round-Trip

*For any* valid monetary value (a `Decimal` with at most 15 digits and 2 decimal places),
storing it in `Member.gross_salary` and reading it back from the database must produce a
value equal to the original `Decimal`. The retrieved value must be a `Decimal` instance,
never a `float`.

**Validates: Requirements 3.2, 8.1, 8.2**

---

### Property 6: months_active Correctness and Non-Negativity

*For any* `date_joined_cooperative` date and any optional `date_left` date,
`Member.months_active` must return a non-negative integer equal to the number of complete
calendar months between `date_joined_cooperative` and `date_left` (or today if `date_left`
is `None`). The result must be `>= 0` even when `date_joined_cooperative` is in the future.

**Validates: Requirements 3.3, 3.4**

---

### Property 7: BR1 — Non-Permanent Member Cannot Be ACTIVE

*For any* `Member` record where `is_permanent_employee` is `False`, any attempt to set
`status` to `ACTIVE` — whether on creation or on a status update — must raise a
`ValidationError` citing BR1; the record's `status` must remain unchanged.

**Validates: Requirements 3.6, 9.1**

---

### Property 8: Member Creation and Status Change Trigger AuditLog

*For any* valid `Member` creation, exactly one `AuditLog` record with `action='MEMBER_CREATED'`
must be written. *For any* `status` change on an existing `Member`, exactly one `AuditLog`
record with `action='MEMBER_STATUS_CHANGED'` must be written, capturing the previous and new
status values.

**Validates: Requirements 3.7**

---

### Property 9: Non-MANAGER Cannot Mutate SystemConfiguration

*For any* authenticated `User` whose role is `ACCOUNTANT`, `CASHIER`, `LOAN_COMMITTEE`, or
`MEMBER`, any attempt to create, update, or delete a `SystemConfiguration` record must return
an authorization error; the configuration record must remain unchanged.

**Validates: Requirements 4.4**

---

### Property 10: SystemConfiguration Update Triggers AuditLog

*For any* valid update to a `SystemConfiguration` record, exactly one `AuditLog` record must
be written capturing the previous `value` as `old_value` and the new `value` as `new_value`
in JSON.

**Validates: Requirements 4.5**

---

### Property 11: loan_ceiling Is Always Positive

*For any* attempted write to `SystemConfiguration` with `key='loan_ceiling'`, a value whose
`Decimal` representation is `<= 0` must be rejected with a `ValidationError`; accepted values
must parse to a `Decimal > 0`.

**Validates: Requirements 4.6**

---

### Property 12: voluntary_savings_interest_rate Is Within [0, 100]

*For any* attempted write to `SystemConfiguration` with
`key='voluntary_savings_interest_rate'`, a value whose `Decimal` representation falls outside
the closed interval `[0, 100]` must be rejected with a `ValidationError`; accepted values
must parse to a `Decimal` in `[0, 100]`.

**Validates: Requirements 4.7**

---

### Property 13: AuditLog Append-Only Invariant

*For any* `AuditLog` record that has been successfully inserted into the database, calling
`save()` on that existing instance must raise `ValueError`; calling `delete()` on it must
also raise `ValueError`. The record must remain in the database unchanged after both
attempted mutations.

**Validates: Requirements 5.2, 5.5**

---

### Property 14: Unauthenticated Access Redirects to Login

*For any* URL in the application that is protected by `LoginRequiredMixin`, an HTTP GET
request made without an authenticated session must receive a redirect response (HTTP 302)
pointing to the login URL; no application data must appear in the response body.

**Validates: Requirements 6.1, 6.3**

---

### Property 15: Wrong-Role Access Returns HTTP 403

*For any* view protected by `RoleRequiredMixin(allowed_roles=[...])`, an authenticated
request from a user whose role is not in `allowed_roles` must receive HTTP 403; no
application data must appear in the response body.

**Validates: Requirements 6.2, 6.4**

---

### Property 16: Monetary Results Are Rounded Using ROUND_HALF_UP to 2 dp

*For any* monetary computation result produced by a service function, the value stored in
the database must equal the computed value rounded to exactly two decimal places using
`ROUND_HALF_UP`; no value requiring more than two decimal places of precision may be stored.

**Validates: Requirements 8.3**

---

### Property 17: Invalid Monetary Values Are Rejected

*For any* value supplied to a `DecimalField(max_digits=15, decimal_places=2)` field that
cannot be represented within those bounds (e.g., more than 15 total digits, or more than
2 decimal places), the model's full validation must raise a `ValidationError` before the
record is saved.

**Validates: Requirements 8.4**

---

### Property 18: calculate_max_loan_amount Formula and Ceiling Cap

*For any* non-negative `voluntary_savings_balance` and `share_capital_balance` values
(both `Decimal`), `calculate_max_loan_amount(member)` must return
`min(6 × (voluntary_savings_balance + share_capital_balance), loan_ceiling)` using `Decimal`
arithmetic throughout. The result must never exceed `loan_ceiling` as read from
`SystemConfiguration`.

**Validates: Requirements 9.3, 9.4**

---

### Property 19: BR5 — Loan Tenor Must Be Within [12, 60] Months

*For any* integer tenor value supplied to the loan validation logic, values strictly outside
the closed interval `[12, 60]` must be rejected with a `ValidationError`; values within
`[12, 60]` inclusive must be accepted.

**Validates: Requirements 9.5**

---

### Property 20: BR8 — Minimum Membership Duration Gate

*For any* `Member` whose `months_active` is less than 6, a loan application submission must
be rejected with a `ValidationError` citing BR8; the rejection must occur regardless of the
member's other attributes (salary, savings balance, etc.).

**Validates: Requirements 9.6**

---

## Testing Strategy

### Framework and Libraries

| Concern | Tool |
|---------|------|
| Unit and integration tests | `django.test.TestCase` |
| Property-based tests | `hypothesis` with `hypothesis-django` strategies |
| Test runner | `python manage.py test` |
| Coverage | `coverage.py` via `python -m coverage run manage.py test` |

### Dual Testing Approach

**Unit tests** (`test_models.py` and `test_services.py` per app) cover:
- Schema checks (field types, `unique=True`, `null=True`, `Meta.ordering`).
- Specific behavioral examples: `date_joined` auto-set, `last_login` updated on auth,
  CSRF rejection, seed configuration values after migration.
- Error conditions: `IntegrityError` on duplicate `username`/`email`, `ValidationError`
  on BR1 violation, `ValueError` from `AuditLog.save()` mutation.
- Portal namespace existence and role assignment.

**Property-based tests** (`test_properties.py` per app) implement Properties 1–20 above
using Hypothesis `@given` decorators with a minimum of 100 examples each.

### Hypothesis Strategies

Each property maps to a Hypothesis `@given` strategy. Key strategies used:

```python
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import from_model

# --- Property 1: User Role Validity ---
# Strategy: generate arbitrary strings and attempt User creation
@given(st.text(min_size=1, max_size=50))
def test_invalid_role_rejected(role_string):
    # only the five valid values should succeed
    ...

# --- Property 6: months_active non-negativity ---
@given(
    date_joined=st.dates(min_value=date(1990, 1, 1), max_value=date(2100, 12, 31)),
    date_left=st.one_of(st.none(), st.dates(min_value=date(1990, 1, 1), max_value=date(2100, 12, 31))),
)
def test_months_active_non_negative(date_joined, date_left):
    member = Member(date_joined_cooperative=date_joined, date_left=date_left)
    assert member.months_active >= 0

# --- Property 13: AuditLog append-only ---
@given(from_model(AuditLog, ...))
def test_auditlog_immutable(log):
    with pytest.raises(ValueError):
        log.pk = log.pk   # keep pk set
        log.save()
    with pytest.raises(ValueError):
        log.delete()

# --- Property 18: calculate_max_loan_amount formula ---
@given(
    voluntary=st.decimals(min_value=Decimal('0'), max_value=Decimal('9999999999999.99'), places=2),
    shares=st.decimals(min_value=Decimal('0'), max_value=Decimal('9999999999999.99'), places=2),
)
def test_max_loan_formula(voluntary, shares):
    ceiling = get_config('loan_ceiling', cast=Decimal)
    result = calculate_max_loan_amount_pure(voluntary, shares, ceiling)
    assert result == min(LOAN_AMOUNT_MULTIPLIER * (voluntary + shares), ceiling)
    assert isinstance(result, Decimal)
```

### Test Configuration Tags

Each property test must include a comment tag in the format:
**Feature: dtu-sacco-initial-setup, Property {N}: {title}**

Example:
```python
# Feature: dtu-sacco-initial-setup, Property 6: months_active Correctness and Non-Negativity
@given(...)
@settings(max_examples=100)
def test_months_active_non_negative(...):
    ...
```

### Unit Test Balance

Property tests handle broad input coverage; unit tests focus on:
- Exactly one or two concrete examples per behavior (not exhaustive enumeration).
- Integration points that Hypothesis strategies cannot easily reach (e.g., HTTP client
  tests for CSRF rejection, role-portal redirect chains).
- Database-level constraint tests (IntegrityError on duplicate keys).

### Test Isolation

- All tests use Django's test database (in-memory SQLite in development).
- No network calls are made; SMS gateway and external APIs are mocked via
  `unittest.mock.patch`.
- Hypothesis database (`hypothesis/` directory) is committed to git for reproducible
  counterexamples.

### Running Tests

```bash
# Run all tests
python manage.py test

# Run with coverage
coverage run manage.py test && coverage report -m

# Run only property tests
python manage.py test accounts.tests.test_properties core.tests.test_properties loans.tests.test_properties
```
