"""
accounts/mixins.py
------------------
Provides RoleRequiredMixin — a class-based view mixin that restricts access
to users whose role is in `allowed_roles`.

Usage::

    from accounts.mixins import RoleRequiredMixin
    from accounts.models import Role

    class MyView(RoleRequiredMixin, View):
        allowed_roles = [Role.MANAGER, Role.ACCOUNTANT]
"""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(LoginRequiredMixin):
    """
    Restrict a CBV to users whose role is in allowed_roles.

    * Unauthenticated requests → redirect to settings.LOGIN_URL
      (handled by LoginRequiredMixin).
    * Authenticated users whose role is not in allowed_roles → HTTP 403.
    * Authenticated users with no role assigned → HTTP 403.

    Set `allowed_roles` on the view class:

        allowed_roles = [Role.MANAGER]
    """

    allowed_roles: list = []

    def dispatch(self, request, *args, **kwargs):
        # Let LoginRequiredMixin handle the unauthenticated case first.
        # If it issues a redirect (302), return it immediately.
        response = super().dispatch(request, *args, **kwargs)
        if response.status_code == 302:
            return response

        user_role = getattr(request.user, 'role', None)
        if not user_role or user_role not in self.allowed_roles:
            raise PermissionDenied
        return response
