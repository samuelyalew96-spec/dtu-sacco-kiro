from django.contrib import admin
from .models import AuditLog, Member, SystemConfiguration


admin.site.register(Member)
admin.site.register(SystemConfiguration)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display  = ('timestamp', 'user', 'action', 'model_name', 'object_id', 'ip_address')
    list_filter   = ('action', 'model_name')
    search_fields = ('action', 'model_name', 'object_id')
    readonly_fields = ('user', 'timestamp', 'action', 'model_name',
                       'object_id', 'old_value', 'new_value', 'ip_address')
    ordering = ('-timestamp',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
