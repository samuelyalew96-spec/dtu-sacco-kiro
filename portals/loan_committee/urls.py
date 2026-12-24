from django.urls import path

from . import views

app_name = 'committee'

urlpatterns = [
    path('dashboard/', views.CommitteeDashboardView.as_view(), name='dashboard'),
    path('queue/', views.LoanQueueView.as_view(), name='queue'),
    path('queue/<int:pk>/', views.ApplicationDetailView.as_view(), name='app_detail'),
    path('queue/<int:pk>/decide/', views.DecideView.as_view(), name='decide'),
    path('queue/<int:pk>/postpone/', views.PostponeView.as_view(), name='postpone'),
    path('disbursed/', views.DisbursedLoansView.as_view(), name='disbursed'),
    path('disbursed/overdue/', views.ApplyOverduePenaltiesView.as_view(), name='overdue'),
    path('disbursed/<int:pk>/grace/', views.GrantHardshipGracePeriodView.as_view(), name='grace'),
    path('disbursed/<int:pk>/default/', views.RecoverDefaultView.as_view(), name='default'),
]
