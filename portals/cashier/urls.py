from django.urls import path

from . import views

app_name = 'cashier'

urlpatterns = [
    path('dashboard/', views.CashierDashboardView.as_view(), name='dashboard'),
    path('deposit/', views.DepositView.as_view(), name='deposit'),
    path('withdrawal/', views.WithdrawalView.as_view(), name='withdrawal'),
    path('disburse/', views.DisburseListView.as_view(), name='disburse_list'),
    path('disburse/<int:pk>/', views.DisburseFormView.as_view(), name='disburse_form'),
    path('repayments/', views.RepaymentView.as_view(), name='repayments'),
    path('receipt/<str:receipt_type>/<int:pk>/', views.ReceiptView.as_view(), name='receipt'),
    # Convenience aliases used by the views after successful postings.
    path('receipt/txn/<int:pk>/', views.ReceiptView.as_view(),
         {'receipt_type': 'txn'}, name='receipt_txn'),
    path('receipt/cheque/<int:pk>/', views.ReceiptView.as_view(),
         {'receipt_type': 'cheque'}, name='receipt_cheque'),
]
