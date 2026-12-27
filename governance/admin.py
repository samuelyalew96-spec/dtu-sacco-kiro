from django.contrib import admin
from .models import GovernanceRecord


@admin.register(GovernanceRecord)
class GovernanceRecordAdmin(admin.ModelAdmin):
    list_display = ('meeting_date', 'title', 'resolution_type', 'recorded_by')
    list_filter = ('resolution_type', 'meeting_date')
    search_fields = ('title', 'summary', 'recorded_by__username')
    readonly_fields = ('recorded_by',)
    ordering = ('-meeting_date', '-pk')

    def save_model(self, request, obj, form, change):
        if not change:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)
