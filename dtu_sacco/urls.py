"""
Root URL configuration.
Includes all five role-portal namespaces plus the accounts auth URLs.
Unauthenticated visitors hitting the root are redirected to login.
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('admin/',      admin.site.urls),
    path('accounts/',   include('accounts.urls',               namespace='accounts')),
    path('manager/',    include('portals.manager.urls',        namespace='manager')),
    path('accountant/', include('portals.accountant.urls',    namespace='accountant')),
    path('cashier/',    include('portals.cashier.urls',       namespace='cashier')),
    path('committee/',  include('portals.loan_committee.urls', namespace='committee')),
    path('member/',     include('portals.member.urls',        namespace='member')),
    path('chatbot/',    include('chatbot.urls',               namespace='chatbot')),
    # Root → role portal router (logged-in users land on their own dashboard)
    path('', RedirectView.as_view(pattern_name='accounts:portal', permanent=False)),
]
