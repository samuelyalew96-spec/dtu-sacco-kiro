"""
portals/member/views.py
-----------------------
Member portal views: dashboard balances and loan status, online loan
application, repayment schedule with principal-only settlement figure
(BR11), and personal statement downloads.
"""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect
from django.views import View
from django.views.generic import TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from core.models import Member
from loans.models import LoanApplication
from loans.services import (
    calculate_max_loan_amount,
    member_queue_position,
    next_installment,
    payoff_figure,
    submit_application,
)
from reports.services import member_ledger_excel, member_statement_pdf
from savings.services import get_or_create_account

ACTIVE_APPLICATION_STATUSES = (
    'QUEUED', 'POSTPONED', 'COMMITTEE_APPROVED', 'APPROVED', 'DISBURSED',
)


def _own_member(user):
    """Resolve the signed-in member profile or refuse access."""
    member = Member.objects.filter(user=user).first()
    if member is None:
        raise PermissionDenied
    return member


class MemberDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MEMBER]
    template_name = 'portals/member/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = _own_member(self.request.user)
        context['member'] = member
        context['account'] = get_or_create_account(member)

        application = LoanApplication.objects.filter(
            member=member, status__in=ACTIVE_APPLICATION_STATUSES,
        ).select_related('guarantor').first()
        context['application'] = application
        context['queue_position'] = member_queue_position(member)
        if application is not None and application.status == LoanApplication.Status.DISBURSED:
            context['next_installment'] = next_installment(application)
            context['payoff'] = payoff_figure(application)
        try:
            context['max_eligible'] = calculate_max_loan_amount(member)
        except ValueError:
            context['max_eligible'] = None
        return context


class LoanApplicationView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MEMBER]
    template_name = 'portals/member/loan_apply.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = _own_member(self.request.user)
        context['member'] = member
        context['married'] = member.marital_status == Member.MaritalStatus.MARRIED
        try:
            context['max_eligible'] = calculate_max_loan_amount(member)
        except ValueError:
            context['max_eligible'] = None
        context['months_active'] = member.months_active
        context['has_active_application'] = LoanApplication.objects.filter(
            member=member, status__in=ACTIVE_APPLICATION_STATUSES,
        ).exists()
        return context

    def post(self, request):
        member = _own_member(request.user)
        guarantor = Member.objects.filter(
            employee_id=(request.POST.get('guarantor_employee_id') or '').strip(),
        ).first()
        try:
            application = submit_application(
                member,
                request.POST.get('amount'),
                request.POST.get('tenor_months'),
                guarantor,
                request.POST.get('spousal_consent') == 'on',
            )
        except ValidationError as exc:
            messages.error(request, f'Application refused: {"; ".join(exc.messages)}')
            return redirect('member:loan_apply')
        messages.success(
            request,
            f'Application submitted. Your FCFS queue number is {application.queue_sequence}.',
        )
        return redirect('member:dashboard')


class RepaymentScheduleView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MEMBER]
    template_name = 'portals/member/schedule.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = _own_member(self.request.user)
        context['member'] = member
        loan = LoanApplication.objects.filter(
            member=member, status=LoanApplication.Status.DISBURSED,
        ).prefetch_related('schedule').first()
        context['loan'] = loan
        context['schedule_rows'] = loan.schedule.all() if loan else []
        context['payoff'] = payoff_figure(loan) if loan else None
        return context


class StatementsView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MEMBER]
    template_name = 'portals/member/statements.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['member'] = _own_member(self.request.user)
        return context


class MemberExcelView(RoleRequiredMixin, View):
    allowed_roles = [Role.MEMBER]

    def get(self, request):
        return member_ledger_excel(_own_member(request.user))


class MemberPdfView(RoleRequiredMixin, View):
    allowed_roles = [Role.MEMBER]

    def get(self, request):
        return member_statement_pdf(_own_member(request.user))
