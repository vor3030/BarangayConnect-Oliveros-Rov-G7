import csv
from collections import OrderedDict
from datetime import timedelta
from io import StringIO

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from accounts.models import User
from announcements.models import Announcement
from concerns.models import ConcernReport
from documents.models import DocumentRequest
from records.views import _sanitize_csv_cell

PERIOD_CHOICES = (
    ("all", "All time"),
    ("30d", "Last 30 days"),
    ("90d", "Last 90 days"),
    ("365d", "Last 12 months"),
)
PERIOD_DAYS = {
    "30d": 30,
    "90d": 90,
    "365d": 365,
}


def _format_duration_hours(hours):
    if hours is None:
        return "No resolved data"
    if hours < 1:
        minutes = max(1, round(hours * 60))
        return f"{minutes} min"
    if hours < 48:
        return f"{hours:.1f} hrs"
    days = hours / 24.0
    return f"{days:.1f} days"


def _recent_month_buckets(months=6):
    now_local = timezone.localtime(timezone.now())
    year = now_local.year
    month = now_local.month
    buckets = []
    for _ in range(months):
        buckets.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    buckets.reverse()
    return buckets


def build_analytics_context(period_key="all"):
    if period_key not in {key for key, _ in PERIOD_CHOICES}:
        period_key = "all"

    now = timezone.now()
    cutoff = now - timedelta(days=PERIOD_DAYS[period_key]) if period_key in PERIOD_DAYS else None

    doc_qs = DocumentRequest.objects.all()
    concern_qs = ConcernReport.objects.all()
    resident_qs = User.objects.filter(is_staff=False)
    announcement_qs = Announcement.objects.all()

    if cutoff is not None:
        doc_qs = doc_qs.filter(created_at__gte=cutoff)
        concern_qs = concern_qs.filter(created_at__gte=cutoff)
        announcement_qs = announcement_qs.filter(posted_at__gte=cutoff)
        period_residents_qs = resident_qs.filter(date_joined__gte=cutoff)
    else:
        period_residents_qs = resident_qs

    # 1. Document request totals & breakdown by type
    doc_totals = doc_qs.aggregate(
        total=Count("pk"),
        pending=Count("pk", filter=Q(status=DocumentRequest.Status.PENDING)),
        approved=Count("pk", filter=Q(status=DocumentRequest.Status.APPROVED)),
        completed=Count("pk", filter=Q(status=DocumentRequest.Status.COMPLETED)),
        rejected=Count("pk", filter=Q(status=DocumentRequest.Status.REJECTED)),
    )
    doc_by_type_raw = {
        row["document_type"]: row
        for row in doc_qs.values("document_type").annotate(
            total=Count("pk"),
            pending=Count("pk", filter=Q(status=DocumentRequest.Status.PENDING)),
            approved=Count("pk", filter=Q(status=DocumentRequest.Status.APPROVED)),
            completed=Count("pk", filter=Q(status=DocumentRequest.Status.COMPLETED)),
            rejected=Count("pk", filter=Q(status=DocumentRequest.Status.REJECTED)),
        )
    }
    doc_type_rows = []
    for value, label in DocumentRequest.DocumentType.choices:
        row = doc_by_type_raw.get(value, {})
        doc_type_rows.append(
            {
                "label": label,
                "total": row.get("total", 0),
                "pending": row.get("pending", 0),
                "approved": row.get("approved", 0),
                "completed": row.get("completed", 0),
                "rejected": row.get("rejected", 0),
            }
        )

    doc_completion_rate = (
        round((doc_totals["completed"] / doc_totals["total"]) * 100, 1)
        if doc_totals["total"]
        else 0.0
    )

    # 2. Community concern totals, categories & resolution turnaround time
    concern_totals = concern_qs.aggregate(
        total=Count("pk"),
        pending=Count("pk", filter=Q(status=ConcernReport.Status.PENDING)),
        in_progress=Count("pk", filter=Q(status=ConcernReport.Status.IN_PROGRESS)),
        resolved=Count("pk", filter=Q(status=ConcernReport.Status.RESOLVED)),
        dismissed=Count("pk", filter=Q(status=ConcernReport.Status.DISMISSED)),
    )
    concern_by_cat_raw = {
        row["category"]: row
        for row in concern_qs.values("category").annotate(
            total=Count("pk"),
            pending=Count("pk", filter=Q(status=ConcernReport.Status.PENDING)),
            in_progress=Count("pk", filter=Q(status=ConcernReport.Status.IN_PROGRESS)),
            resolved=Count("pk", filter=Q(status=ConcernReport.Status.RESOLVED)),
            dismissed=Count("pk", filter=Q(status=ConcernReport.Status.DISMISSED)),
        )
    }
    concern_category_rows = []
    for value, label in ConcernReport.Category.choices:
        row = concern_by_cat_raw.get(value, {})
        concern_category_rows.append(
            {
                "label": label,
                "total": row.get("total", 0),
                "pending": row.get("pending", 0),
                "in_progress": row.get("in_progress", 0),
                "resolved": row.get("resolved", 0),
                "dismissed": row.get("dismissed", 0),
            }
        )

    resolved_timestamps = list(
        concern_qs.filter(
            status=ConcernReport.Status.RESOLVED,
            resolved_at__isnull=False,
        ).values_list("created_at", "resolved_at")
    )
    durations_hours = [
        max(0.0, (resolved_at - created_at).total_seconds() / 3600.0)
        for created_at, resolved_at in resolved_timestamps
    ]
    if durations_hours:
        avg_resolution_hours = round(sum(durations_hours) / len(durations_hours), 2)
        fastest_resolution_hours = round(min(durations_hours), 2)
        slowest_resolution_hours = round(max(durations_hours), 2)
    else:
        avg_resolution_hours = None
        fastest_resolution_hours = None
        slowest_resolution_hours = None

    concern_resolution_rate = (
        round((concern_totals["resolved"] / concern_totals["total"]) * 100, 1)
        if concern_totals["total"]
        else 0.0
    )

    # 3. Resident account totals & 6-month user registration trend
    resident_totals = resident_qs.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(is_active=True)),
        inactive=Count("pk", filter=Q(is_active=False)),
    )
    new_residents_in_period = period_residents_qs.count()

    month_buckets = _recent_month_buckets(months=6)
    bucket_counts = OrderedDict(((year, month), 0) for year, month in month_buckets)
    earliest_year, earliest_month = month_buckets[0]
    earliest_start = timezone.make_aware(
        timezone.datetime(earliest_year, earliest_month, 1, 0, 0, 0),
        timezone.get_current_timezone(),
    )
    for joined_dt in resident_qs.filter(date_joined__gte=earliest_start).values_list(
        "date_joined", flat=True
    ):
        local_dt = timezone.localtime(joined_dt)
        key = (local_dt.year, local_dt.month)
        if key in bucket_counts:
            bucket_counts[key] += 1

    registration_trend_rows = [
        {
            "label": timezone.datetime(year, month, 1).strftime("%b %Y"),
            "count": count,
        }
        for (year, month), count in bucket_counts.items()
    ]

    announcement_total = announcement_qs.count()

    chart_payload = {
        "documentTypes": {
            "labels": [row["label"] for row in doc_type_rows],
            "values": [row["total"] for row in doc_type_rows],
        },
        "concernStatuses": {
            "labels": ["Pending", "In Progress", "Resolved", "Dismissed"],
            "values": [
                concern_totals["pending"],
                concern_totals["in_progress"],
                concern_totals["resolved"],
                concern_totals["dismissed"],
            ],
        },
        "concernCategories": {
            "labels": [row["label"] for row in concern_category_rows],
            "values": [row["total"] for row in concern_category_rows],
        },
        "registrationTrend": {
            "labels": [row["label"] for row in registration_trend_rows],
            "values": [row["count"] for row in registration_trend_rows],
        },
    }

    return {
        "selected_period": period_key,
        "selected_period_label": dict(PERIOD_CHOICES)[period_key],
        "period_choices": PERIOD_CHOICES,
        "doc_totals": doc_totals,
        "doc_completion_rate": doc_completion_rate,
        "doc_type_rows": doc_type_rows,
        "concern_totals": concern_totals,
        "concern_resolution_rate": concern_resolution_rate,
        "concern_category_rows": concern_category_rows,
        "avg_resolution_hours": avg_resolution_hours,
        "avg_resolution_display": _format_duration_hours(avg_resolution_hours),
        "fastest_resolution_display": _format_duration_hours(fastest_resolution_hours),
        "slowest_resolution_display": _format_duration_hours(slowest_resolution_hours),
        "resolved_sample_count": len(durations_hours),
        "resident_totals": resident_totals,
        "new_residents_in_period": new_residents_in_period,
        "registration_trend_rows": registration_trend_rows,
        "announcement_total": announcement_total,
        "analytics_payload": chart_payload,
    }


@login_required
@require_safe
def analytics_dashboard(request):
    if not request.user.is_staff:
        raise PermissionDenied

    period = request.GET.get("period", "all").strip().lower()
    context = build_analytics_context(period)
    return render(request, "analytics/dashboard.html", context)


@login_required
@require_safe
def analytics_export_csv(request):
    if not request.user.is_staff:
        raise PermissionDenied

    period = request.GET.get("period", "all").strip().lower()
    data = build_analytics_context(period)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Barangay Connect — Reporting & Analytics Summary"])
    writer.writerow(["Reporting Period", _sanitize_csv_cell(data["selected_period_label"])])
    writer.writerow([])

    writer.writerow(["Key Performance Indicators", "Value"])
    writer.writerow(["Total Document Requests", data["doc_totals"]["total"]])
    writer.writerow(["Document Completion Rate (%)", data["doc_completion_rate"]])
    writer.writerow(["Total Community Concerns", data["concern_totals"]["total"]])
    writer.writerow(["Concern Resolution Rate (%)", data["concern_resolution_rate"]])
    writer.writerow(["Average Concern Resolution Time", _sanitize_csv_cell(data["avg_resolution_display"])])
    writer.writerow(["Total Resident Accounts", data["resident_totals"]["total"]])
    writer.writerow(["Active Resident Accounts", data["resident_totals"]["active"]])
    writer.writerow(["Published Announcements", data["announcement_total"]])
    writer.writerow([])

    writer.writerow(["Document Requests by Type", "Total", "Pending", "Approved", "Completed", "Rejected"])
    for row in data["doc_type_rows"]:
        writer.writerow([
            _sanitize_csv_cell(row["label"]),
            row["total"],
            row["pending"],
            row["approved"],
            row["completed"],
            row["rejected"],
        ])
    writer.writerow([])

    writer.writerow(["Community Concerns by Category", "Total", "Pending", "In Progress", "Resolved", "Dismissed"])
    for row in data["concern_category_rows"]:
        writer.writerow([
            _sanitize_csv_cell(row["label"]),
            row["total"],
            row["pending"],
            row["in_progress"],
            row["resolved"],
            row["dismissed"],
        ])
    writer.writerow([])

    writer.writerow(["Resident Registrations (Last 6 Months)", "New Accounts"])
    for row in data["registration_trend_rows"]:
        writer.writerow([_sanitize_csv_cell(row["label"]), row["count"]])

    response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="barangay-connect-analytics-{data["selected_period"]}.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    return response
