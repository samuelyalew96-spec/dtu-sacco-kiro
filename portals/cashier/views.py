"""
portals/cashier/views.py
------------------------
Cashier portal views: dashboard, voluntary deposits/withdrawals, approved-loan
cheque disbursement logging (BR7), and printable receipts.
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from core.models import Member
from loans.models import ChequeDisbursement, LoanApplication
from loans.services import (
    disburse_loan,
    next_installment,
    payoff_figure,
    record_installment_payment,
    settle_loan_early,
)
from savings.models import SavingsTransaction
from savings.services import (
    get_or_create_account,
    record_voluntary_deposit,
    record_voluntary_withdrawal,
)


class CashierDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.CASHIER]
    template_name = 'portals/cashier/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        deposits = SavingsTransaction.objects.filter(
            txn_type=SavingsTransaction.TxnType.DEPOSIT,
            timestamp__date=today,
        ).aggregate(total=Sum('amount'))['total']
        withdrawals = SavingsTransaction.objects.filter(
            txn_type=SavingsTransaction.TxnType.WITHDRAWAL,
            timestamp__date=today,
        ).aggregate(total=Sum('amount'))['total']
        context['today_deposits'] = deposits or 0
        context['today_withdrawals'] = withdrawals or 0
        context['approved_undisbursed'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.APPROVED
        ).count()
        context['queued_members'] = Member.objects.filter(
            status=Member.Status.INACTIVE
        ).count()
        return context


class _CounterView(RoleRequiredMixin, TemplateView):
    """Shared plumbing for the deposit and withdrawal forms."""
    allowed_roles = [Role.CASHIER]

    def _member(self, employee_id):
        return Member.objects.filter(employee_id=employee_id).first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['employee_id'] = self.request.GET.get('employee_id', '')
        return context


class DepositView(_CounterView):
    template_name = 'portals/cashier/deposit.html'

    def post(self, request):
        employee_id = (request.POST.get('employee_id') or '').strip()
        amount = (request.POST.get('amount') or '').strip()
        member = self._member(employee_id)
        if member is None:
            messages.error(request, f'No member with employee ID {employee_id}.')
            return redirect('cashier:deposit')
        try:
            txn = record_voluntary_deposit(member, amount, request.user)
        except ValidationError as exc:
            messages.error(request, f'Deposit refused: {"; ".join(exc.messages)}')
            return redirect('cashier:deposit')
        messages.success(request, f'Deposit of {txn.amount} ETB recorded for {member.full_name}.')
        return redirect('cashier:receipt_txn', txn.pk)


class WithdrawalView(_CounterView):
    template_name = 'portals/cashier/withdrawal.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employee_id = context.get('employee_id')
        if employee_id:
            member = self._member(employee_id)
            if member:
                context['balance'] = get_or_create_account(member).voluntary_balance
        return context

    def post(self, request):
        employee_id = (request.POST.get('employee_id') or '').strip()
        amount = (request.POST.get('amount') or '').strip()
        member = self._member(employee_id)
        if member is None:
            messages.error(request, f'No member with employee ID {employee_id}.')
            return redirect('cashier:withdrawal')
        try:
            txn = record_voluntary_withdrawal(member, amount, request.user)
        except ValidationError as exc:
            messages.error(request, f'Withdrawal refused: {"; ".join(exc.messages)}')
            return redirect('cashier:withdrawal')
        messages.success(request, f'Withdrawal of {txn.amount} ETB recorded for {member.full_name}.')
        return redirect('cashier:receipt_txn', txn.pk)


class DisburseListView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.CASHIER]
    template_name = 'portals/cashier/disburse_list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['applications'] = LoanApplication.objects.filter(
            status=LoanApplication.Status.APPROVED
        ).select_related('member', 'guarantor')
        return context


class DisburseFormView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.CASHIER]
    template_name = 'portals/cashier/disburse_form.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['application'] = get_object_or_404(
            LoanApplication.objects.select_related('member', 'guarantor'),
            pk=self.kwargs['pk'],
        )
        return context

    def post(self, request, pk):
        application = get_object_or_404(LoanApplication, pk=pk)
        cheque_date = request.POST.get('cheque_date') or None
        try:
            cheque = disburse_loan(
                application,
                request.POST.get('cheque_number'),
                cheque_date,
                request.POST.get('chairman'),
                request.POST.get('vice_chairman'),
                request.POST.get('cashier_or_accountant'),
                request.user,
            )
        except ValidationError as exc:
            messages.error(request, f'Disbursement refused: {"; ".join(exc.messages)}')
            return redirect('cashier:disburse_form', application.pk)
        messages.success(
            request,
            f'Cheque {cheque.cheque_number} recorded; loan disbursed and schedule generated.',
        )
        return redirect('cashier:receipt_cheque', cheque.pk)


class RepaymentView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.CASHIER]
    template_name = 'portals/cashier/repayments.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employee_id = self.request.GET.get('employee_id', '').strip()
        context['employee_id'] = employee_id
        context['loan'] = None
        if employee_id:
            member = Member.objects.filter(employee_id=employee_id).first()
            if member is not None:
                context['loan'] = LoanApplication.objects.filter(
                    member=member, status=LoanApplication.Status.DISBURSED,
                ).select_related('member').first()
                if context['loan'] is not None:
                    context['next_installment'] = next_installment(context['loan'])
                    context['payoff'] = payoff_figure(context['loan'])
        return context

    def post(self, request):
        employee_id = (request.POST.get('employee_id') or '').strip()
        member = Member.objects.filter(employee_id=employee_id).first()
        loan = LoanApplication.objects.filter(
            member=member, status=LoanApplication.Status.DISBURSED,
        ).first() if member is not None else None
        if loan is None:
            messages.error(request, f'No disbursed loan was found for employee ID {employee_id}.')
            return redirect(f'{request.path}?employee_id={employee_id}')

        action = request.POST.get('action')
        try:
            if action == 'installment':
                installment = record_installment_payment(loan, user=request.user)
                total_collected = installment.amount_due + installment.penalty_amount
                messages.success(
                    request,
                    f'Installment {installment.installment_no} payment of '
                    f'{total_collected} ETB recorded, including '
                    f'{installment.penalty_amount} ETB in penalties.',
                )
            elif action == 'settlement':
                amount = settle_loan_early(loan, request.user)
                messages.success(request, f'Early settlement of {amount} ETB principal recorded.')
            else:
                messages.error(request, 'Choose an installment payment or early settlement.')
        except ValidationError as exc:
            messages.error(request, f'Repayment refused: {"; ".join(exc.messages)}')
        return redirect(f'{request.path}?employee_id={employee_id}')


class ReceiptView(RoleRequiredMixin, TemplateView):
    """Print-friendly receipt for a counter transaction or a cheque record."""
    allowed_roles = [Role.CASHIER]
    template_name = 'portals/cashier/receipt.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        receipt_type = self.kwargs['receipt_type']
        pk = self.kwargs['pk']
        if receipt_type == 'txn':
            txn = get_object_or_404(
                SavingsTransaction.objects.select_related('account__member'),
                pk=pk,
            )
            context['txn'] = txn
            context['member'] = txn.account.member
            context['account'] = txn.account
        elif receipt_type == 'cheque':
            cheque = get_object_or_404(
                ChequeDisbursement.objects.select_related('loan__member'),
                pk=pk,
            )
            context['cheque'] = cheque
            context['member'] = cheque.loan.member
        else:
            context['txn'] = None
            context['cheque'] = None
            context['member'] = None
        return context
