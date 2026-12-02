from django.contrib import admin

from .models import ConcernReport, ConcernReportLog


class ConcernReportLogInline(admin.TabularInline):
    model = ConcernReportLog
    extra = 0
    readonly_fields = ("previous_status", "new_status", "changed_by", "note", "changed_at")
    can_delete = False


@admin.register(ConcernReport)
class ConcernReportAdmin(admin.ModelAdmin):
    list_display = (
        "reference_code",
        "category",
        "location_tag",
        "user",
        "status",
        "created_at",
        "resolved_at",
    )
    list_filter = ("status", "category", "created_at")
    list_select_related = ("user", "reviewed_by")
    search_fields = ("location_tag", "description", "user__full_name", "user__email", "user__username")
    readonly_fields = ("photo_size", "photo_url", "created_at", "updated_at", "resolved_at")
    inlines = [ConcernReportLogInline]
