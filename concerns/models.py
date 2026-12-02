from django.conf import settings
from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone


class ConcernReport(models.Model):
    class Category(models.TextChoices):
        STREETLIGHT = "Streetlight & Electricity", "Streetlight & Electricity"
        DRAINAGE = "Drainage & Flooding", "Drainage & Flooding"
        WASTE = "Waste & Sanitation", "Waste & Sanitation"
        ROAD = "Road & Sidewalk Repair", "Road & Sidewalk Repair"
        SAFETY = "Public Safety & Hazard", "Public Safety & Hazard"
        NOISE = "Noise & Peace and Order", "Noise & Peace and Order"
        OTHER = "Other Community Concern", "Other Community Concern"

    class Status(models.TextChoices):
        PENDING = "Pending", "Pending"
        IN_PROGRESS = "In Progress", "In Progress"
        RESOLVED = "Resolved", "Resolved"
        DISMISSED = "Dismissed", "Dismissed"

    ALLOWED_TRANSITIONS = {
        Status.PENDING: (Status.IN_PROGRESS, Status.RESOLVED, Status.DISMISSED),
        Status.IN_PROGRESS: (Status.RESOLVED, Status.DISMISSED),
        Status.RESOLVED: (),
        Status.DISMISSED: (),
    }

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="concern_reports",
    )
    category = models.CharField(
        max_length=50,
        choices=Category.choices,
        default=Category.OTHER,
    )
    description = models.TextField(
        max_length=1500,
        validators=[MinLengthValidator(10)],
    )
    photo_data = models.BinaryField(editable=False)
    photo_size = models.PositiveIntegerField(default=0)
    photo_url = models.CharField(max_length=255, blank=True)
    location_tag = models.CharField(
        max_length=255,
        validators=[MinLengthValidator(3)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_concern_reports",
    )
    staff_remarks = models.TextField(blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["user", "status"], name="concerns_user_status_idx"),
            models.Index(fields=["status", "created_at"], name="concerns_status_created_idx"),
            models.Index(fields=["status", "resolved_at"], name="concerns_status_resolved_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "Pending",
                        "In Progress",
                        "Resolved",
                        "Dismissed",
                    ]
                ),
                name="concerns_valid_status_choice",
            ),
            models.CheckConstraint(
                condition=Q(
                    category__in=[
                        "Streetlight & Electricity",
                        "Drainage & Flooding",
                        "Waste & Sanitation",
                        "Road & Sidewalk Repair",
                        "Public Safety & Hazard",
                        "Noise & Peace and Order",
                        "Other Community Concern",
                    ]
                ),
                name="concerns_valid_category_choice",
            ),
            models.CheckConstraint(
                condition=~Q(description=""),
                name="concerns_description_non_empty",
            ),
            models.CheckConstraint(
                condition=~Q(location_tag=""),
                name="concerns_location_non_empty",
            ),
            models.CheckConstraint(
                condition=Q(photo_size__gt=0),
                name="concerns_photo_required",
            ),
            models.CheckConstraint(
                condition=Q(resolved_at__isnull=True) | Q(status="Resolved"),
                name="concerns_resolved_at_only_when_resolved",
            ),
        ]

    def save(self, *args, **kwargs):
        if "photo_data" not in self.get_deferred_fields():
            raw = self.photo_data
            self.photo_size = len(raw) if raw else 0
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and "photo_data" in update_fields and "photo_size" not in update_fields:
                kwargs["update_fields"] = [*update_fields, "photo_size"]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference_code} - {self.location_tag} ({self.status})"

    @property
    def reference_code(self):
        year = timezone.localtime(self.created_at).year if self.created_at else timezone.localdate().year
        if self.pk is None:
            return f"RPT-{year}-DRAFT"
        return f"RPT-{year}-{self.pk:04d}"

    @property
    def status_slug(self):
        return self.status.lower().replace(" ", "-")

    @property
    def is_editable_by_resident(self):
        return self.status == self.Status.PENDING

    @property
    def is_deletable_by_resident(self):
        return self.status == self.Status.PENDING

    @property
    def is_deletable_by_staff(self):
        return self.status == self.Status.DISMISSED

    @property
    def allowed_next_statuses(self):
        return self.ALLOWED_TRANSITIONS.get(self.status, ())

    def can_transition_to(self, new_status):
        return new_status in self.allowed_next_statuses

    def get_absolute_url(self):
        return reverse("concerns:detail", args=[self.pk])

    def get_photo_endpoint(self):
        if self.photo_url:
            return self.photo_url
        if self.pk is not None:
            return reverse("concerns:photo", args=[self.pk])
        return ""


class ConcernReportLog(models.Model):
    report = models.ForeignKey(
        ConcernReport,
        on_delete=models.CASCADE,
        related_name="status_logs",
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="concern_status_logs",
    )
    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(
        max_length=20,
        choices=ConcernReport.Status.choices,
    )
    note = models.TextField(blank=True, max_length=500)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["changed_at", "id"]

    def __str__(self):
        return f"{self.report.reference_code}: {self.previous_status or 'New'} -> {self.new_status}"
