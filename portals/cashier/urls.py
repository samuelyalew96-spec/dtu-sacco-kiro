from django.urls import path
from . import views

app_name = 'cashier'

urlpatterns = [
    path('dashboard/', views.DashboardView.as_view(), name='dashboard'),
]
