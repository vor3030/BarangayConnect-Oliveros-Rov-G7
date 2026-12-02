import csv
from datetime import date, datetime, time
from io import StringIO

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from .models import ActivityLog

VALID_MODULES = {choice for choice, _ in ActivityLog.Module.choices}
VALID_ACTIONS = {choice for choice, _ in ActivityLog.Action.choices}
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_EXPORT_ROWS = 5000


def _parse_iso_date(raw_value):
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _sanitize_csv_cell(value):
    text = str(value or "").replace("\x00", "")
    if text and text[0] in CSV_FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _filter_activity_logs(request):
    base_qs = ActivityLog.objects.select_related("actor")
    selected_module = request.GET.get("module", "").strip()
    selected_action = request.GET.get("action", "").strip()
    search_query = request.GET.get("q", "").strip()
    date_from_raw = request.GET.get("date_from", "").strip()
    date_to_raw = request.GET.get("date_to", "").strip()

    date_from = _parse_iso_date(date_from_raw)
    date_to = _parse_iso_date(date_to_raw)
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from

    filtered_qs = base_qs
    if selected_module in VALID_MODULES:
        filtered_qs = filtered_qs.filter(module=selected_module)
    else:
        selected_module = ""

    if selected_action in VALID_ACTIONS:
        filtered_qs = filtered_qs.filter(action=selected_action)
    else:
        selected_action = ""

    tz = timezone.get_current_timezone()
    if date_from is not None:
        start_dt = timezone.make_aware(datetime.combine(date_from, time.min), tz)
        filtered_qs = filtered_qs.filter(created_at__gte=start_dt)
    if date_to is not None:
        end_dt = timezone.make_aware(datetime.combine(date_to, time.max), tz)
        filtered_qs = filtered_qs.filter(created_at__lte=end_dt)

    if search_query:
        filtered_qs = filtered_qs.filter(
            Q(target_reference__icontains=search_query)
            | Q(summary__icontains=search_query)
            | Q(actor_name__icontains=search_query)
            | Q(previous_state__icontains=search_query)
            | Q(new_state__icontains=search_query)
        )

    filters = {
        "selected_module": selected_module,
        "selected_action": selected_action,
        "search_query": search_query,
        "date_from": date_from.isoformat() if date_from else "",
        "date_to": date_to.isoformat() if date_to else "",
    }
    return base_qs, filtered_qs, filters


@login_required
@require_safe
def record_list(request):
    if not request.user.is_staff:
        raise PermissionDenied

    base_qs, filtered_qs, filters = _filter_activity_logs(request)
    counts = base_qs.aggregate(
        total_logs=Count("pk"),
        document_logs=Count("pk", filter=Q(module=ActivityLog.Module.DOCUMENTS)),
        concern_logs=Count("pk", filter=Q(module=ActivityLog.Module.CONCERNS)),
        announcement_logs=Count("pk", filter=Q(module=ActivityLog.Module.ANNOUNCEMENTS)),
        account_logs=Count("pk", filter=Q(module=ActivityLog.Module.ACCOUNTS)),
    )

    paginator = Paginator(filtered_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    query_params = request.GET.copy()
    query_params.pop("page", None)

    return render(
        request,
        "records/record_list.html",
        {
            "page_obj": page_obj,
            "logs": page_obj.object_list,
            "counts": counts,
            "modules": ActivityLog.Module.choices,
            "actions": ActivityLog.Action.choices,
            "filter_querystring": query_params.urlencode(),
            **filters,
        },
    )


@login_required
@require_safe
def record_export_csv(request):
    if not request.user.is_staff:
        raise PermissionDenied

    _, filtered_qs, _ = _filter_activity_logs(request)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Timestamp",
            "Module",
            "Action",
            "Reference",
            "Actor",
            "Role",
            "Previous State",
            "New State",
            "Summary",
        ]
    )
    for entry in filtered_qs[:MAX_EXPORT_ROWS]:
        timestamp = timezone.localtime(entry.created_at).strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow(
            [
                _sanitize_csv_cell(timestamp),
                _sanitize_csv_cell(entry.module),
                _sanitize_csv_cell(entry.action),
                _sanitize_csv_cell(entry.target_reference),
                _sanitize_csv_cell(entry.actor_name or "System"),
                _sanitize_csv_cell(entry.actor_role or "System"),
                _sanitize_csv_cell(entry.previous_state),
                _sanitize_csv_cell(entry.new_state),
                _sanitize_csv_cell(entry.summary),
            ]
        )

    response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="barangay-connect-records-log.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    return response
