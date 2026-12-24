# chatbot/services.py
# Business-rule logic for the chatbot app lives here, not in views or models.

FAQS = (
    (
        ('compulsory', 'salary', 'deduction', 'payroll', '70/30', 'savings split'),
        'BR2: 10% of gross salary is deducted monthly. The deduction is split 70% to '
        'compulsory savings and 30% to share capital.',
    ),
    (
        ('eligib', 'six months', '6 months', 'membership'),
        'BR8: You need at least 6 months of active membership to apply. Your maximum '
        'is 6 times voluntary savings plus share capital (BR3), up to ETB 300,000 (BR4). '
        'Loan tenor must be 12–60 months (BR5), and members cannot have another active '
        'loan or application (BR6).',
    ),
    (
        ('multiplier', 'six times', '6x', 'maximum loan', 'loan amount', 'loan ceiling'),
        'BR3/BR4: The maximum is 6 times your voluntary savings plus share capital, '
        'capped at ETB 300,000.',
    ),
    (
        ('guarant',),
        'BR9: A guarantor must be an ACTIVE member, cannot be the applicant, and cannot '
        'guarantee another active loan at the same time.',
    ),
    (
        ('queue', 'first come', 'fcfs', 'postpon'),
        'BR10: Applications are handled first-come, first-served. Under BR12, a queued '
        'application may be postponed once for 3–12 months without losing its queue position.',
    ),
    (
        ('active loan', 'another loan', 'existing loan', 'pending application'),
        'BR6: A member cannot apply while they have another active loan or application.',
    ),
    (
        ('tenor', 'term', 'repayment period', '12-60', '12 to 60'),
        'BR5: Loan repayment tenor must be between 12 and 60 monthly installments.',
    ),
    (
        ('settle', 'early payment', 'early repayment', 'outstanding principal', 'interest'),
        'BR11: Early settlement is the unpaid principal only. No future/ongoing interest '
        'is charged.',
    ),
)


def answer_question(question):
    """Return a short deterministic answer for a supported SACCO FAQ."""
    normalized = ' '.join((question or '').lower().split())
    if not normalized:
        return 'Please enter a question about savings, loans, guarantors, repayment, or the queue.'
    for keywords, answer in FAQS:
        if any(keyword in normalized for keyword in keywords):
            return answer
    return (
        'I can help with compulsory savings, loan eligibility and limits, guarantors, '
        'the FCFS queue and postponement, or early settlement. Try asking about one of these.'
    )
