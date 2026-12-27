"""
accounts/views.py
-----------------
Post-login role routing. After successful authentication every user is sent
to the dashboard of their own role portal; roles without a mapped portal get
HTTP 403. No business logic lives here — this file only routes.
"""
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.views import View
from django.views.generic import TemplateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import Role
from .forms import MemberRegistrationForm
from .services import register_member

# Map each of the five roles to its portal dashboard URL name.
ROLE_PORTAL_MAP = {
    'MANAGER':        'manager:dashboard',
    'ACCOUNTANT':     'accountant:dashboard',
    'CASHIER':        'cashier:dashboard',
    'LOAN_COMMITTEE': 'committee:dashboard',
    'MEMBER':         'member:dashboard',
}


class RoleRedirectView(LoginRequiredMixin, View):
    """
    Redirect the authenticated user to their own role dashboard.
    Anonymous visitors are redirected to the login page by LoginRequiredMixin.
    """

    def get(self, request, *args, **kwargs):
        target = ROLE_PORTAL_MAP.get(request.user.role)
        if target is None:
            # A role with no mapped portal (e.g. empty role) is unauthorized.
            raise PermissionDenied
        return redirect(target)


class RegisterView(RoleRequiredMixin, TemplateView):
    """Manager-only registration for permanent employees."""
    allowed_roles = [Role.MANAGER]
    template_name = 'accounts/register.html'

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, {'form': MemberRegistrationForm()})

    def post(self, request, *args, **kwargs):
        form = MemberRegistrationForm(request.POST)
        if form.is_valid():
            try:
                register_member(form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(request, 'Member registered and activated successfully.')
                return redirect('manager:dashboard')
        return render(request, self.template_name, {'form': form})
