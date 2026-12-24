"""
portals/accountant/views.py
---------------------------
Accountant portal views: dashboard, Excel payroll import, member ledgers,
report exports, and the annual dividend trigger. Views delegate every
business decision to savings/services.py.
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from core.models import Member
from loans.models import LoanApplication
from reports.services import member_ledger_excel, member_statement_pdf
from savings.services import (
    account_totals,
    allocate_dividends,
    credit_voluntary_interest_for_active_members,
    import_payroll_sheet,
)


class AccountantDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.ACCOUNTANT]
    template_name = 'portals/accountant/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['totals'] = account_totals()
        context['disbursed_loans'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.DISBURSED
        ).count()
        context['active_members'] = Member.objects.filter(
            status=Member.Status.ACTIVE
        ).count()
        context['members'] = Member.objects.filter(status=Member.Status.ACTIVE).order_by('employee_id')
        return context


class PayrollImportView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.ACCOUNTANT]
    template_name = 'portals/accountant/payroll_import.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['month'] = self.request.GET.get('month', '')
        context.setdefault('summary', None)
        return context

    def post(self, request):
        month = (request.POST.get('month') or '').strip()
        file = request.FILES.get('payroll_file')
        if not month or len(month) != 7 or '-' not in month:
            messages.error(request, 'Provide the payroll month in YYYY-MM format.')
            return redirect('accountant:payroll_import')
        if file is None or not file.name.lower().endswith('.xlsx'):
            messages.error(request, 'Upload the DTU Finance deduction sheet as an .xlsx file.')
            return redirect('accountant:payroll_import')

        try:
            from openpyxl import load_workbook
            workbook = load_workbook(file, read_only=True, data_only=True)
        except Exception as exc:
            messages.error(request, f'Could not read the workbook: {exc}')
            return redirect('accountant:payroll_import')

        try:
            summary = import_payroll_sheet(workbook, month, request.user)
        except ValidationError as exc:
            messages.error(request, f'Import refused: {"; ".join(exc.messages)}')
            return redirect('accountant:payroll_import')

        messages.success(
            request,
            f'Imported {summary["rows"]} row(s) for {month}: '
            f'{summary["compulsory_total"]} ETB compulsory, '
            f'{summary["share_total"]} ETB share capital credited.',
        )
        return self.render_to_response(
            self.get_context_data(summary=summary, month=month)
        )


class MemberLedgerView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.ACCOUNTANT]
    template_name = 'portals/accountant/member_ledger.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employee_id = self.request.GET.get('employee_id', '').strip()
        context['employee_id'] = employee_id
        context['member'] = None
        context['transactions'] = []
        if employee_id:
            member = Member.objects.filter(employee_id=employee_id).first()
            context['member'] = member
            if member is None:
                messages.error(self.request, f'No member with employee ID {employee_id}.')
            else:
                from savings.services import get_or_create_account
                account = get_or_create_account(member)
                context['account'] = account
                context['transactions'] = account.transactions.all()[:200]
        return context


class ReportsView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.ACCOUNTANT]
    template_name = 'portals/accountant/reports.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['members'] = Member.objects.filter(
            status=Member.Status.ACTIVE
        ).order_by('employee_id')
        return context


class ExcelExportView(RoleRequiredMixin, View):
    allowed_roles = [Role.ACCOUNTANT]

    def get(self, request, member_pk):
        member = get_object_or_404(Member, pk=member_pk)
        return member_ledger_excel(member)


class PdfExportView(RoleRequiredMixin, View):
    allowed_roles = [Role.ACCOUNTANT]

    def get(self, request, member_pk):
        member = get_object_or_404(Member, pk=member_pk)
        return member_statement_pdf(member)


class DividendAllocateView(RoleRequiredMixin, View):
    allowed_roles = [Role.ACCOUNTANT]

    def post(self, request):
        raw = (request.POST.get('net_surplus') or '').strip()
        if not raw:
            messages.error(request, 'Enter the annual net surplus to allocate.')
            return redirect('accountant:reports')
        try:
            credited = allocate_dividends(raw, request.user)
            messages.success(request, f'Dividends allocated to {credited} member(s).')
        except ValidationError as exc:
            messages.error(request, f'Allocation refused: {"; ".join(exc.messages)}')
        return redirect('accountant:reports')


class VoluntaryInterestCreditView(RoleRequiredMixin, View):
    allowed_roles = [Role.ACCOUNTANT]

    def post(self, request):
        try:
            credited = credit_voluntary_interest_for_active_members(request.user)
        except ValidationError as exc:
            messages.error(request, f'Interest credit refused: {"; ".join(exc.messages)}')
        else:
            messages.success(request, f'Voluntary interest credited to {credited} member(s).')
        return redirect('accountant:reports')
