"""
portals/loan_committee/views.py
--------------------------------
Loan Committee portal views: dashboard, strict FCFS queue (BR10),
application detail with automated eligibility checks, approve/reject
decisions, and one-time postponement (BR12).
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.utils.dateparse import parse_date
from django.views import View
from django.views.generic import TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from core.constants import (
    LOAN_TENOR_MAX_MONTHS,
    LOAN_TENOR_MIN_MONTHS,
    LOAN_MIN_MEMBERSHIP_MONTHS,
)
from core.services import get_config
from loans.models import LoanApplication
from loans.services import (
    apply_overdue_penalties_and_requeue,
    calculate_max_loan_amount,
    decide_application,
    grant_hardship_grace_period,
    payoff_figure,
    postpone_application,
    queue_head,
    recover_default_from_guarantor,
    validate_guarantor,
)


class CommitteeDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.LOAN_COMMITTEE]
    template_name = 'portals/loan_committee/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['queued_count'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.QUEUED
        ).count()
        context['approved_count'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.APPROVED
        ).count()
        context['rejected_count'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.REJECTED
        ).count()
        context['disbursed_count'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.DISBURSED
        ).count()
        context['head'] = queue_head()
        return context


class LoanQueueView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.LOAN_COMMITTEE]
    template_name = 'portals/loan_committee/queue.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        applications = LoanApplication.objects.filter(
            status__in=[LoanApplication.Status.QUEUED, LoanApplication.Status.POSTPONED],
        ).select_related('member', 'guarantor')
        context['applications'] = applications
        head = queue_head()
        context['head_pk'] = head.pk if head else None
        context['ceiling'] = get_config('loan_ceiling')
        return context


class DisbursedLoansView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.LOAN_COMMITTEE]
    template_name = 'portals/loan_committee/disbursed.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        applications = LoanApplication.objects.filter(
            status=LoanApplication.Status.DISBURSED,
        ).select_related('member', 'guarantor').prefetch_related('schedule')
        context['applications'] = [
            {'loan': application, 'outstanding': payoff_figure(application)}
            for application in applications
        ]
        return context


class ApplyOverduePenaltiesView(RoleRequiredMixin, View):
    allowed_roles = [Role.LOAN_COMMITTEE]

    def post(self, request):
        result = apply_overdue_penalties_and_requeue(request.user)
        messages.success(
            request,
            f'Overdue processing complete: {result["penalized"]} penalty(ies) applied; '
            f'{result["requeued"]} postponed application(s) re-queued.',
        )
        return redirect('committee:disbursed')


class GrantHardshipGracePeriodView(RoleRequiredMixin, View):
    allowed_roles = [Role.LOAN_COMMITTEE]

    def post(self, request, pk):
        application = get_object_or_404(
            LoanApplication, pk=pk, status=LoanApplication.Status.DISBURSED,
        )
        until_date = parse_date(request.POST.get('until_date', ''))
        if until_date is None:
            messages.error(request, 'Enter a valid grace period end date.')
            return redirect('committee:disbursed')
        try:
            grant_hardship_grace_period(application, until_date, request.user)
        except ValidationError as exc:
            messages.error(request, f'Grace period refused: {"; ".join(exc.messages)}')
            return redirect('committee:disbursed')
        messages.success(
            request,
            f'Hardship grace period granted for loan #{application.queue_sequence} '
            f'through {until_date}.',
        )
        return redirect('committee:disbursed')


class RecoverDefaultView(RoleRequiredMixin, View):
    allowed_roles = [Role.LOAN_COMMITTEE]

    def post(self, request, pk):
        application = get_object_or_404(
            LoanApplication, pk=pk, status=LoanApplication.Status.DISBURSED,
        )
        try:
            recover_default_from_guarantor(application, request.user)
        except ValidationError as exc:
            messages.error(request, f'Default recovery refused: {"; ".join(exc.messages)}')
            return redirect('committee:disbursed')
        messages.success(
            request,
            f'Loan #{application.queue_sequence} marked defaulted; guarantor liability recorded.',
        )
        return redirect('committee:disbursed')


class ApplicationDetailView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.LOAN_COMMITTEE]
    template_name = 'portals/loan_committee/app_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        application = get_object_or_404(
            LoanApplication.objects.select_related('member', 'guarantor'),
            pk=self.kwargs['pk'],
        )
        context['application'] = application
        member = application.member

        checks = []
        try:
            max_amount = calculate_max_loan_amount(member)
            checks.append(('Maximum eligible amount (BR3/BR4)',
                           f'{max_amount} ETB (ceiling {get_config("loan_ceiling")} ETB)', True))
            amount_ok = application.requested_amount <= max_amount
            checks.append(('Requested amount within limit',
                           f'{application.requested_amount} ETB requested', amount_ok))
        except ValueError as exc:
            max_amount = None
            checks.append(('Maximum eligible amount (BR3/BR4)', str(exc), False))
            checks.append(('Requested amount within limit', 'cannot evaluate', False))

        tenor_ok = LOAN_TENOR_MIN_MONTHS <= application.tenor_months <= LOAN_TENOR_MAX_MONTHS
        checks.append(('Tenor within 12–60 months (BR5)',
                       f'{application.tenor_months} months', tenor_ok))

        months_ok = member.months_active >= LOAN_MIN_MEMBERSHIP_MONTHS
        checks.append((f'Membership ≥ {LOAN_MIN_MEMBERSHIP_MONTHS} months (BR8)',
                       f'{member.months_active} months active', months_ok))

        try:
            validate_guarantor(application.guarantor, member)
            guarantor_note = (
                f'{application.guarantor.full_name} ({application.guarantor.employee_id}) '
                f'is ACTIVE and not guaranteeing another loan'
            )
            guarantor_ok = True
        except ValidationError as exc:
            guarantor_note = '; '.join(exc.messages)
            guarantor_ok = False
        checks.append(('Guarantor eligibility (BR9)', guarantor_note, guarantor_ok))

        married = member.marital_status == 'MARRIED'
        consent_ok = (not married) or application.spousal_consent
        consent_note = (
            f'Consent on file — married member' if married
            else 'Not married — consent not required'
        )
        checks.append(('Spousal consent (BR6)', consent_note, consent_ok))
        context['checks'] = checks

        head = queue_head()
        context['is_head'] = (
            application.status == LoanApplication.Status.QUEUED
            and head is not None and head.pk == application.pk
        )
        context['eligible'] = all(ok for _, _, ok in checks)
        return context


class DecideView(RoleRequiredMixin, View):
    allowed_roles = [Role.LOAN_COMMITTEE]

    def post(self, request, pk):
        application = get_object_or_404(LoanApplication, pk=pk)
        try:
            decide_application(
                application,
                request.POST.get('decision'),
                request.POST.get('reason', ''),
                request.user,
            )
        except ValidationError as exc:
            messages.error(request, f'Decision refused: {"; ".join(exc.messages)}')
            return redirect('committee:app_detail', application.pk)
        messages.success(request, f'Application #{application.queue_sequence} '
                                  f'{application.status.lower()}.')
        return redirect('committee:queue')


class PostponeView(RoleRequiredMixin, View):
    allowed_roles = [Role.LOAN_COMMITTEE]

    def post(self, request, pk):
        application = get_object_or_404(LoanApplication, pk=pk)
        try:
            postpone_application(application, request.POST.get('months'), request.user)
        except ValidationError as exc:
            messages.error(request, f'Postponement refused: {"; ".join(exc.messages)}')
            return redirect('committee:app_detail', application.pk)
        messages.success(
            request,
            f'Application #{application.queue_sequence} postponed until '
            f'{application.postponed_until}.',
        )
        return redirect('committee:queue')
