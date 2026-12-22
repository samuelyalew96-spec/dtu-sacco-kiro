from django.views.generic import TemplateView
from accounts.mixins import RoleRequiredMixin
from accounts.models import Role


class DashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = [Role.MEMBER]
    template_name = 'portals/member/dashboard.html'
