from django.views.generic import TemplateView
from accounts.mixins import RoleRequiredMixin
from accounts.models import Role


class DashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.ACCOUNTANT]
    template_name = 'portals/accountant/dashboard.html'
