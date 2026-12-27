# DTU SACCO

DTU SACCO is a Django web application for managing cooperative membership,
savings, payroll deductions, loans, governance records, reporting, and role-based
portals.

## Requirements

- Python 3.11 or newer
- pip

## Set up and run locally

From the project root, install the dependencies and initialize the database:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open <http://127.0.0.1:8000/> and sign in with one of the demo accounts below.
The seed command prepares the database and can be run again to restore the demo
passwords.

## Demo logins

All five demo roles use the password `123456`.

| Role | Username |
| --- | --- |
| Manager | `smoke_manager` |
| Accountant | `smoke_accountant` |
| Cashier | `smoke_cashier` |
| Loan Committee | `smoke_loan_committee` |
| Member | `smoke_loan_applicant` |

These credentials are for local development only. Change or remove them before
deploying the application in any shared or production environment.

## Tests

Run the Django test suite with:

```bash
python manage.py test
```
