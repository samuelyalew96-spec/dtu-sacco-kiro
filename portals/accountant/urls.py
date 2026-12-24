from django.urls import path

from . import views

app_name = 'accountant'

urlpatterns = [
    path('dashboard/', views.AccountantDashboardView.as_view(), name='dashboard'),
    path('payroll/import/', views.PayrollImportView.as_view(), name='payroll_import'),
    path('ledger/', views.MemberLedgerView.as_view(), name='member_ledger'),
    path('reports/', views.ReportsView.as_view(), name='reports'),
    path('reports/excel/<int:member_pk>/', views.ExcelExportView.as_view(), name='export_excel'),
    path('reports/pdf/<int:member_pk>/', views.PdfExportView.as_view(), name='export_pdf'),
    path('dividends/', views.DividendAllocateView.as_view(), name='dividends'),
    path('reports/credit-voluntary-interest/', views.VoluntaryInterestCreditView.as_view(),
         name='credit_voluntary_interest'),
]
