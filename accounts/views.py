"""
accounts/views.py
-----------------
Post-login role routing. After successful authentication every user is sent
to the dashboard of their own role portal; roles without a mapped portal get
HTTP 403. No business logic lives here — this file only routes.
"""
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.views import View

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
