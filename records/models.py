from django.conf import settings
from django.db import models
from django.db.models import Q


class ActivityLog(models.Model):
    class Module(models.TextChoices):
        ACCOUNTS = "Accounts", "Accounts"
        DOCUMENTS = "Document Requests", "Document Requests"
        CONCERNS = "Community Concerns", "Community Concerns"
        ANNOUNCEMENTS = "Announcements", "Announcements"

    class Action(models.TextChoices):
        CREATED = "Created", "Created"
        UPDATED = "Updated", "Updated"
        STATUS_CHANGED = "Status Changed", "Status Changed"
        REMOVED = "Removed", "Removed"
        REGISTERED = "Registered", "Registered"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    actor_name = models.CharField(max_length=120, blank=True)
    actor_role = models.CharField(max_length=20, blank=True)
    module = models.CharField(max_length=32, choices=Module.choices)
    action = models.CharField(max_length=32, choices=Action.choices)
    target_reference = models.CharField(max_length=120)
    target_url = models.CharField(max_length=255, blank=True)
    summary = models.CharField(max_length=500)
    previous_state = models.CharField(max_length=64, blank=True)
    new_state = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["-created_at"], name="records_created_idx"),
            models.Index(fields=["module", "-created_at"], name="records_module_created_idx"),
            models.Index(fields=["action", "-created_at"], name="records_action_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    module__in=[
                        "Accounts",
                        "Document Requests",
                        "Community Concerns",
                        "Announcements",
                    ]
                ),
                name="records_valid_module_choice",
            ),
            models.CheckConstraint(
                condition=Q(
                    action__in=[
                        "Created",
                        "Updated",
                        "Status Changed",
                        "Removed",
                        "Registered",
                    ]
                ),
                name="records_valid_action_choice",
            ),
            models.CheckConstraint(
                condition=~Q(target_reference=""),
                name="records_target_reference_non_empty",
            ),
            models.CheckConstraint(
                condition=~Q(summary=""),
                name="records_summary_non_empty",
            ),
        ]

    def __str__(self):
        return f"[{self.module}] {self.action} {self.target_reference}"

    @property
    def action_slug(self):
        return self.action.lower().replace(" ", "-")
