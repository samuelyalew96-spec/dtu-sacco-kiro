"""
portals/manager/urls.py
-----------------------
Manager portal routes (namespace `manager`, mounted at /manager/).
"""
from django.urls import path

from . import views

app_name = 'manager'

urlpatterns = [
    path('dashboard/', views.ManagerDashboardView.as_view(), name='dashboard'),
    path('loans/<int:pk>/decide/', views.ManagerLoanDecisionView.as_view(), name='decide_loan'),
    path('backup/', views.DatabaseBackupView.as_view(), name='db_backup'),
    path('governance/', views.GovernanceRecordsView.as_view(), name='governance_records'),
    path('members/', views.PendingMembersListView.as_view(), name='pending_members'),
    path('members/<int:pk>/approve/', views.ApproveMemberView.as_view(), name='approve_member'),
    path('members/<int:pk>/reject/', views.RejectMemberView.as_view(), name='reject_member'),
    path('config/', views.SystemConfigView.as_view(), name='system_config'),
    path('audit/', views.AuditLogListView.as_view(), name='audit_log'),
    path('exit-clearance/', views.ExitClearanceView.as_view(), name='exit_clearance'),
]
