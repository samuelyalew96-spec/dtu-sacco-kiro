from django.contrib import admin

from .models import SavingsAccount, SavingsTransaction


@admin.register(SavingsAccount)
class SavingsAccountAdmin(admin.ModelAdmin):
    list_display = ('member', 'compulsory_balance', 'voluntary_balance', 'share_capital_balance')
    search_fields = ('member__employee_id', 'member__full_name')
    ordering = ('member__employee_id',)


@admin.register(SavingsTransaction)
class SavingsTransactionAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'account', 'txn_type', 'balance_category', 'amount', 'period_month')
    list_filter = ('txn_type', 'balance_category')
    search_fields = ('account__member__employee_id', 'reference')
    ordering = ('-timestamp',)
