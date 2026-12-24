"""
portals/manager/views.py
------------------------
Manager portal views. Every view is restricted to the MANAGER role via
RoleRequiredMixin. Views stay thin: decisions are delegated to
core.services (approve/reject member, update configuration).
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import ListView, TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from core.models import AuditLog, Member, SystemConfiguration
from core.services import (
    approve_member_registration,
    process_member_exit,
    reject_member_registration,
    update_system_configuration,
)

# The four seeded configuration keys the Manager may edit.
CONFIG_KEYS = [
    'loan_interest_rate',
    'voluntary_savings_interest_rate',
    'loan_ceiling',
    'dividend_distribution_enabled',
]


class ManagerDashboardView(RoleRequiredMixin, TemplateView):
    """Manager landing page: governance summary cards."""
    allowed_roles = [Role.MANAGER]
    template_name = 'portals/manager/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['pending_members_count'] = Member.objects.filter(
            status=Member.Status.INACTIVE
        ).count()
        context['active_members_count'] = Member.objects.filter(
            status=Member.Status.ACTIVE
        ).count()
        context['exited_members_count'] = Member.objects.filter(
            status=Member.Status.EXITED
        ).count()
        context['total_members_count'] = Member.objects.count()
        context['configurations'] = SystemConfiguration.objects.all()
        context['recent_audit_entries'] = AuditLog.objects.all()[:5]
        return context


class PendingMembersListView(RoleRequiredMixin, ListView):
    """Registrations awaiting the Manager's employment verification."""
    allowed_roles = [Role.MANAGER]
    template_name = 'portals/manager/pending_members.html'
    context_object_name = 'members'
    queryset = Member.objects.filter(status=Member.Status.INACTIVE)
    paginate_by = 20


class ApproveMemberView(RoleRequiredMixin, View):
    """POST-only action: activate a pending registration (BR1 enforced)."""
    allowed_roles = [Role.MANAGER]

    def post(self, request, pk):
        member = get_object_or_404(Member, pk=pk)
        try:
            approve_member_registration(member, request.user, ip_address=request.META.get('REMOTE_ADDR'))
            messages.success(
                request, f'{member.full_name} was approved and is now an active member.'
            )
        except ValidationError as exc:
            messages.error(request, f'Approval refused: {"; ".join(exc.messages)}')
        return redirect('manager:pending_members')


class RejectMemberView(RoleRequiredMixin, View):
    """POST-only action: reject a pending registration with a reason."""
    allowed_roles = [Role.MANAGER]

    def post(self, request, pk):
        member = get_object_or_404(Member, pk=pk)
        reason = request.POST.get('reason', '').strip()
        if not reason:
            messages.error(request, 'Rejection refused: a reason is required.')
            return redirect('manager:pending_members')
        try:
            reject_member_registration(
                member, request.user, reason=reason,
                ip_address=request.META.get('REMOTE_ADDR'),
            )
            messages.success(request, f'{member.full_name} was rejected and marked exited.')
        except ValidationError as exc:
            messages.error(request, f'Rejection refused: {"; ".join(exc.messages)}')
        return redirect('manager:pending_members')


class SystemConfigView(RoleRequiredMixin, TemplateView):
    """
    Render and apply the configurable financial parameters.
    Numeric bounds are validated by SystemConfiguration.clean().
    """
    allowed_roles = [Role.MANAGER]
    template_name = 'portals/manager/system_config.html'
    success_url = reverse_lazy('manager:system_config')

    def _current_values(self):
        cfgs = {c.key: c for c in SystemConfiguration.objects.filter(key__in=CONFIG_KEYS)}
        return {
            key: (cfgs[key].value if key in cfgs else '')
            for key in CONFIG_KEYS
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['values'] = self._current_values()
        context['objects'] = {
            c.key: c for c in SystemConfiguration.objects.filter(key__in=CONFIG_KEYS)
        }
        return context

    def post(self, request):
        updated, failed = 0, []
        for key in CONFIG_KEYS:
            raw = request.POST.get(key, '').strip()
            if key == 'dividend_distribution_enabled':
                value = 'True' if raw == 'True' else 'False'
            else:
                value = raw
            if not value:
                continue
            try:
                update_system_configuration(
                    key, value, request.user,
                    ip_address=request.META.get('REMOTE_ADDR'),
                )
                updated += 1
            except ValidationError as exc:
                failed.append(f'{key}: {"; ".join(exc.messages)}')
        if failed:
            messages.error(request, 'Some values were refused: ' + ' | '.join(failed))
        elif updated:
            messages.success(request, f'{updated} configuration value(s) updated.')
        else:
            messages.info(request, 'No changes submitted.')
        return redirect(self.success_url)


class AuditLogListView(RoleRequiredMixin, ListView):
    """Filterable, newest-first audit trail for governance review."""
    allowed_roles = [Role.MANAGER]
    template_name = 'portals/manager/audit_log.html'
    context_object_name = 'entries'
    paginate_by = 50

    def get_queryset(self):
        qs = AuditLog.objects.select_related('user').all()
        params = self.request.GET
        action = params.get('action', '').strip()
        model_name = params.get('model_name', '').strip()
        date_from = params.get('date_from', '').strip()
        date_to = params.get('date_to', '').strip()
        if action:
            qs = qs.filter(action__icontains=action)
        if model_name:
            qs = qs.filter(model_name__icontains=model_name)
        if date_from:
            qs = qs.filter(timestamp__date__gte=date_from)
        if date_to:
            qs = qs.filter(timestamp__date__lte=date_to)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filters'] = {
            'action': self.request.GET.get('action', ''),
            'model_name': self.request.GET.get('model_name', ''),
            'date_from': self.request.GET.get('date_from', ''),
            'date_to': self.request.GET.get('date_to', ''),
        }
        context['actions'] = (
            AuditLog.objects.order_by().values_list('action', flat=True).distinct()
        )
        return context


class ExitClearanceView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MANAGER]
    template_name = 'portals/manager/exit_clearance.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['members'] = Member.objects.filter(
            status__in=[Member.Status.ACTIVE, Member.Status.INACTIVE]
        ).order_by('employee_id')
        return context

    def post(self, request):
        member = get_object_or_404(Member, pk=request.POST.get('member_pk'))
        try:
            process_member_exit(
                member,
                request.POST.get('reason', ''),
                request.user,
            )
            messages.success(request, f'{member.full_name} completed exit clearance.')
        except ValidationError as exc:
            messages.error(request, f'Exit clearance refused: {"; ".join(exc.messages)}')
        return redirect('manager:exit_clearance')
