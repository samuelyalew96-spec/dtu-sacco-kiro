from django.urls import path

from . import views

app_name = 'committee'

urlpatterns = [
    path('dashboard/', views.CommitteeDashboardView.as_view(), name='dashboard'),
    path('queue/', views.LoanQueueView.as_view(), name='queue'),
    path('queue/<int:pk>/', views.ApplicationDetailView.as_view(), name='app_detail'),
    path('queue/<int:pk>/decide/', views.DecideView.as_view(), name='decide'),
    path('queue/<int:pk>/postpone/', views.PostponeView.as_view(), name='postpone'),
]
