from django.contrib import admin

from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "module", "action", "target_reference", "actor_name", "actor_role")
    list_filter = ("module", "action", "actor_role", "created_at")
    search_fields = ("target_reference", "summary", "actor_name")
    readonly_fields = (
        "actor",
        "actor_name",
        "actor_role",
        "module",
        "action",
        "target_reference",
        "target_url",
        "summary",
        "previous_state",
        "new_state",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
