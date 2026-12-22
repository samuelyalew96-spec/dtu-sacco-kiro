from django.views.generic import TemplateView
from accounts.mixins import RoleRequiredMixin
from accounts.models import Role


class DashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.LOAN_COMMITTEE]
    template_name = 'portals/loan_committee/dashboard.html'
