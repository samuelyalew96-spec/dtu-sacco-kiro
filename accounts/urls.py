"""
accounts/urls.py
----------------
Authentication URL patterns: login, logout, and role-based portal router.
"""
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

app_name = 'accounts'

urlpatterns = [
    path(
        'login/',
        LoginView.as_view(template_name='accounts/login.html'),
        name='login',
    ),
    path(
        'logout/',
        LogoutView.as_view(next_page='accounts:login'),
        name='logout',
    ),
]
