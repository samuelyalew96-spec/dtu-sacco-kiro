"""
core/constants.py
-----------------
Named constants encoding the non-configurable business rules.
Import from here rather than hard-coding literals anywhere else.

BR2  – compulsory monthly deduction split (70 % regular savings / 30 % share capital)
BR3  – maximum loan amount multiplier (6×)
BR5  – loan tenor bounds in calendar months (12 – 60, inclusive)
BR8  – minimum cooperative membership months before a loan application is accepted (6)
"""

from decimal import Decimal

# BR2: Compulsory deduction split ratios
COMPULSORY_SAVINGS_RATIO = Decimal('0.70')   # 70 % credited to regular savings
COMPULSORY_SHARE_RATIO   = Decimal('0.30')   # 30 % credited to share capital

# BR3: Loan amount multiplier
LOAN_AMOUNT_MULTIPLIER = Decimal('6')

# BR5: Loan tenor bounds (calendar months, inclusive)
LOAN_TENOR_MIN_MONTHS = 12
LOAN_TENOR_MAX_MONTHS = 60

# BR8: Minimum active-membership duration before loan eligibility
LOAN_MIN_MEMBERSHIP_MONTHS = 6
