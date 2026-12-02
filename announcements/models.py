from django.conf import settings
from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse


class Announcement(models.Model):
    class Category(models.TextChoices):
        GENERAL = "General Notice", "General Notice"
        HEALTH_SAFETY = "Public Health & Safety", "Public Health & Safety"
        SCHEDULE = "Schedule & Office Hours", "Schedule & Office Hours"
        EVENT = "Community Event", "Community Event"
        EMERGENCY = "Emergency Advisory", "Emergency Advisory"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="announcements",
    )
    title = models.CharField(
        max_length=150,
        validators=[MinLengthValidator(5)],
    )
    category = models.CharField(
        max_length=32,
        choices=Category.choices,
        default=Category.GENERAL,
    )
    content = models.TextField(
        max_length=4000,
        validators=[MinLengthValidator(10)],
    )
    is_pinned = models.BooleanField(default=False)
    posted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_pinned", "-posted_at", "-id"]
        indexes = [
            models.Index(fields=["-is_pinned", "-posted_at"], name="announcements_feed_idx"),
            models.Index(fields=["category", "-posted_at"], name="announcements_cat_posted_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(title=""),
                name="announcements_title_non_empty",
            ),
            models.CheckConstraint(
                condition=~Q(content=""),
                name="announcements_content_non_empty",
            ),
            models.CheckConstraint(
                condition=Q(
                    category__in=[
                        "General Notice",
                        "Public Health & Safety",
                        "Schedule & Office Hours",
                        "Community Event",
                        "Emergency Advisory",
                    ]
                ),
                name="announcements_valid_category_choice",
            ),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("announcements:detail", args=[self.pk])


class Notification(models.Model):
    class Category(models.TextChoices):
        ANNOUNCEMENT = "Announcement", "Announcement"
        DOCUMENT = "Document Request", "Document Request"
        CONCERN = "Concern Report", "Concern Report"
        SYSTEM = "System", "System"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(
        max_length=32,
        choices=Category.choices,
        default=Category.SYSTEM,
    )
    title = models.CharField(max_length=150)
    message = models.CharField(max_length=500)
    link_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["recipient", "is_read", "-created_at"],
                name="notifications_inbox_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(title=""),
                name="notifications_title_non_empty",
            ),
            models.CheckConstraint(
                condition=~Q(message=""),
                name="notifications_message_non_empty",
            ),
            models.CheckConstraint(
                condition=Q(
                    category__in=[
                        "Announcement",
                        "Document Request",
                        "Concern Report",
                        "System",
                    ]
                ),
                name="notifications_valid_category_choice",
            ),
            models.CheckConstraint(
                condition=Q(read_at__isnull=True) | Q(is_read=True),
                name="notifications_read_at_requires_is_read",
            ),
        ]

    def __str__(self):
        return f"{self.recipient_id}: {self.title}"
