from django.contrib import admin

from .models import ChequeDisbursement, LoanApplication, RepaymentSchedule


class RepaymentScheduleInline(admin.TabularInline):
    model = RepaymentSchedule
    extra = 0
    readonly_fields = ('installment_no', 'due_date', 'amount_due',
                       'principal_component', 'interest_component', 'paid')


@admin.register(LoanApplication)
class LoanApplicationAdmin(admin.ModelAdmin):
    list_display = ('queue_sequence', 'member', 'requested_amount', 'tenor_months',
                    'status', 'guarantor', 'submitted_at')
    list_filter = ('status',)
    search_fields = ('member__employee_id', 'member__full_name', 'guarantor__employee_id')
    ordering = ('queue_sequence',)
    inlines = [RepaymentScheduleInline]


@admin.register(ChequeDisbursement)
class ChequeDisbursementAdmin(admin.ModelAdmin):
    list_display = ('cheque_number', 'cheque_date', 'amount', 'loan', 'recorded_by')
    search_fields = ('cheque_number',)
    ordering = ('-cheque_date',)


@admin.register(RepaymentSchedule)
class RepaymentScheduleAdmin(admin.ModelAdmin):
    list_display = ('loan', 'installment_no', 'due_date', 'amount_due', 'paid')
    list_filter = ('paid',)
    ordering = ('loan', 'installment_no')
