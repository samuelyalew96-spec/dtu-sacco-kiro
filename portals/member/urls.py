from django.urls import path

from . import views

app_name = 'member'

urlpatterns = [
    path('dashboard/', views.MemberDashboardView.as_view(), name='dashboard'),
    path('apply/', views.LoanApplicationView.as_view(), name='loan_apply'),
    path('schedule/', views.RepaymentScheduleView.as_view(), name='schedule'),
    path('statements/', views.StatementsView.as_view(), name='statements'),
    path('statements/excel/', views.MemberExcelView.as_view(), name='dl_excel'),
    path('statements/pdf/', views.MemberPdfView.as_view(), name='dl_pdf'),
]
