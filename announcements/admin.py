from django.contrib import admin

from .models import Announcement, Notification


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "is_pinned", "author", "posted_at")
    list_filter = ("category", "is_pinned", "posted_at")
    list_select_related = ("author",)
    search_fields = ("title", "content", "author__full_name", "author__email")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "category", "is_read", "created_at")
    list_filter = ("category", "is_read", "created_at")
    list_select_related = ("recipient",)
    search_fields = ("title", "message", "recipient__full_name", "recipient__email")
