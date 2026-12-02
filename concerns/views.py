from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from announcements.models import Notification
from announcements.services import notify_user
from records.models import ActivityLog
from records.services import record_activity

from .forms import ConcernReportForm, ConcernReportReviewForm
from .models import ConcernReport, ConcernReportLog

VALID_STATUSES = {choice for choice, _ in ConcernReport.Status.choices}
VALID_CATEGORIES = {choice for choice, _ in ConcernReport.Category.choices}
MAX_BIGINT_PK = 9_223_372_036_854_775_807


def _parse_search_pk(search_query):
    """Safely extract a bounded positive integer PK from a search string or RPT code."""
    cleaned = search_query.strip().upper()
    if cleaned.isdigit():
        candidate = cleaned
    elif cleaned.startswith("RPT"):
        tail = cleaned.rsplit("-", 1)[-1]
        candidate = "".join(ch for ch in tail if ch.isdigit())
    else:
        return None
    if not candidate:
        return None
    try:
        parsed = int(candidate)
    except ValueError:
        return None
    if 1 <= parsed <= MAX_BIGINT_PK:
        return parsed
    return None


def summarize_concerns(queryset):
    return queryset.aggregate(
        total_concerns=Count("pk"),
        pending_concerns=Count("pk", filter=Q(status=ConcernReport.Status.PENDING)),
        in_progress_concerns=Count("pk", filter=Q(status=ConcernReport.Status.IN_PROGRESS)),
        resolved_concerns=Count("pk", filter=Q(status=ConcernReport.Status.RESOLVED)),
        dismissed_concerns=Count("pk", filter=Q(status=ConcernReport.Status.DISMISSED)),
    )


def build_concern_steps(report):
    status = report.status
    if status == ConcernReport.Status.DISMISSED:
        return [
            {
                "label": "Submitted",
                "detail": "Received with photo evidence and location tag.",
                "state": "done",
                "tone": "done",
            },
            {
                "label": "Dismissed",
                "detail": report.staff_remarks or "Closed by barangay staff.",
                "state": "rejected",
                "tone": "rejected",
            },
        ]

    return [
        {
            "label": "Pending review",
            "detail": "Logged and waiting for barangay staff verification.",
            "state": "current" if status == ConcernReport.Status.PENDING else "done",
            "tone": "pending" if status == ConcernReport.Status.PENDING else "done",
        },
        {
            "label": "In Progress",
            "detail": "Assigned to barangay personnel for on-site action.",
            "state": (
                "current"
                if status == ConcernReport.Status.IN_PROGRESS
                else ("done" if status == ConcernReport.Status.RESOLVED else "upcoming")
            ),
            "tone": (
                "approved"
                if status == ConcernReport.Status.IN_PROGRESS
                else ("done" if status == ConcernReport.Status.RESOLVED else "upcoming")
            ),
        },
        {
            "label": "Resolved",
            "detail": "Issue addressed and closed by barangay staff.",
            "state": "done" if status == ConcernReport.Status.RESOLVED else "upcoming",
            "tone": "completed" if status == ConcernReport.Status.RESOLVED else "upcoming",
        },
    ]


def _save_resident_concern(form, user, is_create):
    with transaction.atomic():
        photo_bytes = form.cleaned_data.get("photo")
        if is_create:
            report = form.save(commit=False)
            report.user = user
            report.status = ConcernReport.Status.PENDING
            report.photo_data = photo_bytes
            report.photo_size = len(photo_bytes)
            report.photo_url = ""
            report.save()
            report.photo_url = reverse("concerns:photo", args=[report.pk])
            report.save(update_fields=["photo_url"])
            ConcernReportLog.objects.create(
                report=report,
                changed_by=user,
                previous_status="",
                new_status=ConcernReport.Status.PENDING,
                note=f"Concern report submitted by resident at {report.location_tag}.",
            )
            record_activity(
                user,
                module=ActivityLog.Module.CONCERNS,
                action=ActivityLog.Action.CREATED,
                target_reference=report.reference_code,
                target_url=reverse("concerns:review", args=[report.pk]),
                summary=f"Reported {report.category} concern at {report.location_tag}.",
                new_state=ConcernReport.Status.PENDING,
            )
            return report

        locked = (
            ConcernReport.objects.select_for_update()
            .defer("photo_data")
            .get(pk=form.instance.pk)
        )
        if not locked.is_editable_by_resident:
            form.add_error(
                None,
                f"This report is already {locked.status} and can no longer be edited.",
            )
            return None

        changed_labels = [
            form.fields[name].label or name
            for name in form.changed_data
            if name in ("category", "location_tag", "description", "photo")
        ]
        report = form.save(commit=False)
        report.status = ConcernReport.Status.PENDING
        update_fields = ["category", "location_tag", "description", "updated_at"]
        if photo_bytes is not None:
            report.photo_data = photo_bytes
            report.photo_size = len(photo_bytes)
            report.photo_url = reverse("concerns:photo", args=[report.pk])
            update_fields.extend(["photo_data", "photo_size", "photo_url"])
        report.save(update_fields=update_fields)
        if changed_labels:
            ConcernReportLog.objects.create(
                report=report,
                changed_by=user,
                previous_status=ConcernReport.Status.PENDING,
                new_status=ConcernReport.Status.PENDING,
                note=f"Resident updated: {', '.join(changed_labels)}.",
            )
            record_activity(
                user,
                module=ActivityLog.Module.CONCERNS,
                action=ActivityLog.Action.UPDATED,
                target_reference=report.reference_code,
                target_url=reverse("concerns:review", args=[report.pk]),
                summary=f"Resident updated {', '.join(changed_labels)}.",
                previous_state=ConcernReport.Status.PENDING,
                new_state=ConcernReport.Status.PENDING,
            )
        return report


@login_required
@require_safe
def concern_list(request):
    if request.user.is_staff:
        return redirect("concerns:manage_list")

    base_qs = (
        ConcernReport.objects.filter(user=request.user)
        .select_related("reviewed_by")
        .defer("photo_data")
    )
    counts = summarize_concerns(base_qs)

    selected_status = request.GET.get("status", "").strip()
    search_query = request.GET.get("q", "").strip()

    filtered_qs = base_qs
    if selected_status in VALID_STATUSES:
        filtered_qs = filtered_qs.filter(status=selected_status)
    else:
        selected_status = ""

    if search_query:
        query_filter = (
            Q(category__icontains=search_query)
            | Q(location_tag__icontains=search_query)
            | Q(description__icontains=search_query)
        )
        parsed_pk = _parse_search_pk(search_query)
        if parsed_pk is not None:
            query_filter |= Q(pk=parsed_pk)
        filtered_qs = filtered_qs.filter(query_filter)

    return render(
        request,
        "concerns/concern_list.html",
        {
            "reports": filtered_qs,
            "counts": counts,
            "selected_status": selected_status,
            "search_query": search_query,
            "status_choices": ConcernReport.Status.choices,
        },
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def concern_create(request):
    if request.user.is_staff:
        raise PermissionDenied

    form = ConcernReportForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
    )
    if form.is_valid():
        report = _save_resident_concern(form, request.user, is_create=True)
        if report is not None:
            messages.success(
                request,
                f"Concern report {report.reference_code} was submitted and is now Pending review.",
            )
            return redirect("concerns:detail", pk=report.pk)
    elif request.method == "POST":
        messages.error(
            request,
            "Please fix the highlighted errors before submitting your community concern report.",
        )

    return render(
        request,
        "concerns/concern_form.html",
        {
            "form": form,
            "is_edit": False,
        },
    )


@login_required
@require_safe
def concern_detail(request, pk):
    report = get_object_or_404(
        ConcernReport.objects.select_related("user", "reviewed_by")
        .defer("photo_data")
        .prefetch_related("status_logs__changed_by"),
        pk=pk,
    )
    if not request.user.is_staff and report.user_id != request.user.pk:
        raise PermissionDenied

    return render(
        request,
        "concerns/concern_detail.html",
        {
            "report": report,
            "status_steps": build_concern_steps(report),
            "status_logs": report.status_logs.all(),
        },
    )


@login_required
@require_safe
@never_cache
def concern_photo(request, pk):
    row = (
        ConcernReport.objects.filter(pk=pk)
        .values("user_id", "photo_data")
        .first()
    )
    if row is None or not row["photo_data"]:
        raise Http404
    if not request.user.is_staff and row["user_id"] != request.user.pk:
        raise PermissionDenied
    response = HttpResponse(bytes(row["photo_data"]), content_type="image/jpeg")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def concern_update(request, pk):
    if request.user.is_staff:
        raise PermissionDenied

    report = get_object_or_404(ConcernReport.objects.defer("photo_data"), pk=pk)
    if report.user_id != request.user.pk:
        raise PermissionDenied

    if not report.is_editable_by_resident:
        messages.error(
            request,
            f"Report {report.reference_code} is already {report.status} and can no longer be edited.",
        )
        return redirect("concerns:detail", pk=report.pk)

    form = ConcernReportForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        instance=report,
    )
    if form.is_valid():
        updated = _save_resident_concern(form, request.user, is_create=False)
        if updated is not None:
            messages.success(request, f"Concern report {updated.reference_code} was updated.")
            return redirect("concerns:detail", pk=updated.pk)
    elif request.method == "POST":
        messages.error(
            request,
            "Please fix the highlighted errors before saving changes to your report.",
        )

    return render(
        request,
        "concerns/concern_form.html",
        {
            "form": form,
            "report": report,
            "is_edit": True,
        },
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def concern_delete(request, pk):
    if request.user.is_staff:
        raise PermissionDenied

    report = get_object_or_404(ConcernReport.objects.defer("photo_data"), pk=pk)
    if report.user_id != request.user.pk:
        raise PermissionDenied

    if not report.is_deletable_by_resident:
        messages.error(
            request,
            f"Report {report.reference_code} is already {report.status} and cannot be cancelled.",
        )
        return redirect("concerns:detail", pk=report.pk)

    if request.method == "POST":
        with transaction.atomic():
            locked = get_object_or_404(
                ConcernReport.objects.select_for_update().defer("photo_data"),
                pk=report.pk,
                user=request.user,
            )
            if not locked.is_deletable_by_resident:
                messages.error(
                    request,
                    f"Report {locked.reference_code} is already {locked.status} and cannot be cancelled.",
                )
                return redirect("concerns:detail", pk=locked.pk)
            reference_code = locked.reference_code
            location_tag = locked.location_tag
            locked.delete()
            record_activity(
                request.user,
                module=ActivityLog.Module.CONCERNS,
                action=ActivityLog.Action.REMOVED,
                target_reference=reference_code,
                summary=f"Resident cancelled pending concern report at {location_tag}.",
                previous_state=ConcernReport.Status.PENDING,
                new_state="Cancelled",
            )
        messages.success(
            request,
            f"Concern report {reference_code} ({location_tag}) was cancelled and removed.",
        )
        return redirect("concerns:list")

    return render(
        request,
        "concerns/concern_confirm_delete.html",
        {"report": report},
    )


@login_required
@require_safe
def admin_concern_list(request):
    if not request.user.is_staff:
        raise PermissionDenied

    base_qs = (
        ConcernReport.objects.select_related("user", "reviewed_by")
        .defer("photo_data")
    )
    counts = summarize_concerns(base_qs)

    selected_status = request.GET.get("status", "").strip()
    selected_category = request.GET.get("category", "").strip()
    search_query = request.GET.get("q", "").strip()

    filtered_qs = base_qs
    if selected_status in VALID_STATUSES:
        filtered_qs = filtered_qs.filter(status=selected_status)
    else:
        selected_status = ""

    if selected_category in VALID_CATEGORIES:
        filtered_qs = filtered_qs.filter(category=selected_category)
    else:
        selected_category = ""

    if search_query:
        query_filter = (
            Q(category__icontains=search_query)
            | Q(location_tag__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(user__full_name__icontains=search_query)
            | Q(user__email__icontains=search_query)
            | Q(user__username__icontains=search_query)
        )
        parsed_pk = _parse_search_pk(search_query)
        if parsed_pk is not None:
            query_filter |= Q(pk=parsed_pk)
        filtered_qs = filtered_qs.filter(query_filter)

    return render(
        request,
        "concerns/admin_concern_list.html",
        {
            "reports": filtered_qs,
            "counts": counts,
            "selected_status": selected_status,
            "selected_category": selected_category,
            "search_query": search_query,
            "categories": ConcernReport.Category.choices,
            "status_choices": ConcernReport.Status.choices,
        },
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def admin_concern_review(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied

    report = get_object_or_404(
        ConcernReport.objects.select_related("user", "reviewed_by")
        .defer("photo_data")
        .prefetch_related("status_logs__changed_by"),
        pk=pk,
    )
    can_transition = bool(report.allowed_next_statuses)
    form = (
        ConcernReportReviewForm(
            request.POST if request.method == "POST" else None,
            instance=report,
        )
        if can_transition
        else None
    )

    if request.method == "POST":
        if not can_transition:
            messages.error(
                request,
                f"Report {report.reference_code} is already {report.status} and cannot be transitioned further.",
            )
            return redirect("concerns:review", pk=report.pk)

        if form.is_valid():
            new_status = form.cleaned_data["status"]
            remarks = form.cleaned_data["staff_remarks"]
            with transaction.atomic():
                locked = get_object_or_404(
                    ConcernReport.objects.select_for_update().defer("photo_data"),
                    pk=report.pk,
                )
                if not locked.can_transition_to(new_status):
                    messages.error(
                        request,
                        f"Report {locked.reference_code} is currently {locked.status} and cannot change to {new_status}.",
                    )
                    return redirect("concerns:review", pk=locked.pk)

                previous_status = locked.status
                locked.status = new_status
                locked.staff_remarks = remarks
                locked.reviewed_by = request.user
                update_fields = ["status", "staff_remarks", "reviewed_by", "updated_at"]
                if new_status == ConcernReport.Status.RESOLVED:
                    locked.resolved_at = timezone.now()
                    update_fields.append("resolved_at")
                locked.save(update_fields=update_fields)
                ConcernReportLog.objects.create(
                    report=locked,
                    changed_by=request.user,
                    previous_status=previous_status,
                    new_status=new_status,
                    note=remarks or f"Status updated to {new_status} by barangay staff.",
                )
                notify_user(
                    locked.user,
                    category=Notification.Category.CONCERN,
                    title=f"{locked.reference_code} is now {new_status}",
                    message=(
                        f"Your concern report at {locked.location_tag} was updated to {new_status}."
                        + (f" Staff remarks: {remarks}" if remarks else "")
                    ),
                    link_url=locked.get_absolute_url(),
                )
                record_activity(
                    request.user,
                    module=ActivityLog.Module.CONCERNS,
                    action=ActivityLog.Action.STATUS_CHANGED,
                    target_reference=locked.reference_code,
                    target_url=reverse("concerns:review", args=[locked.pk]),
                    summary=remarks or f"Staff updated concern at {locked.location_tag} to {new_status}.",
                    previous_state=previous_status,
                    new_state=new_status,
                )
            messages.success(
                request,
                f"Concern report {report.reference_code} status updated to {new_status}.",
            )
            return redirect("concerns:review", pk=report.pk)
        messages.error(
            request,
            "Please fix the highlighted errors before updating this concern report.",
        )

    return render(
        request,
        "concerns/admin_concern_review.html",
        {
            "report": report,
            "form": form,
            "can_transition": can_transition,
            "status_steps": build_concern_steps(report),
            "status_logs": report.status_logs.all(),
        },
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def admin_concern_delete(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied

    report = get_object_or_404(
        ConcernReport.objects.select_related("user").defer("photo_data"),
        pk=pk,
    )
    if not report.is_deletable_by_staff:
        messages.error(
            request,
            f"Only Dismissed reports can be removed by staff. Report {report.reference_code} is {report.status}.",
        )
        return redirect("concerns:review", pk=report.pk)

    if request.method == "POST":
        with transaction.atomic():
            locked = get_object_or_404(
                ConcernReport.objects.select_for_update().defer("photo_data"),
                pk=report.pk,
            )
            if not locked.is_deletable_by_staff:
                messages.error(
                    request,
                    f"Only Dismissed reports can be removed by staff. Report {locked.reference_code} is {locked.status}.",
                )
                return redirect("concerns:review", pk=locked.pk)
            reference_code = locked.reference_code
            location_tag = locked.location_tag
            locked.delete()
            record_activity(
                request.user,
                module=ActivityLog.Module.CONCERNS,
                action=ActivityLog.Action.REMOVED,
                target_reference=reference_code,
                summary=f"Staff removed dismissed concern report at {location_tag}.",
                previous_state=ConcernReport.Status.DISMISSED,
                new_state="Removed",
            )
        messages.success(
            request,
            f"Dismissed concern report {reference_code} ({location_tag}) was permanently removed.",
        )
        return redirect("concerns:manage_list")

    return render(
        request,
        "concerns/admin_concern_confirm_delete.html",
        {"report": report},
    )
