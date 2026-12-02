from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from records.models import ActivityLog
from records.services import record_activity

from .forms import AnnouncementForm
from .models import Announcement, Notification
from .services import broadcast_announcement, sanitize_internal_link

VALID_CATEGORIES = {choice for choice, _ in Announcement.Category.choices}
VALID_NOTIFICATION_FILTERS = {"all", "unread"}


@login_required
@require_safe
def announcement_list(request):
    base_qs = Announcement.objects.select_related("author")
    selected_category = request.GET.get("category", "").strip()
    search_query = request.GET.get("q", "").strip()

    filtered_qs = base_qs
    if selected_category in VALID_CATEGORIES:
        filtered_qs = filtered_qs.filter(category=selected_category)
    else:
        selected_category = ""

    if search_query:
        filtered_qs = filtered_qs.filter(
            Q(title__icontains=search_query)
            | Q(content__icontains=search_query)
            | Q(category__icontains=search_query)
        )

    counts = base_qs.aggregate(
        total_announcements=Count("pk"),
        pinned_announcements=Count("pk", filter=Q(is_pinned=True)),
        emergency_announcements=Count(
            "pk", filter=Q(category=Announcement.Category.EMERGENCY)
        ),
    )

    return render(
        request,
        "announcements/announcement_list.html",
        {
            "announcements": filtered_qs,
            "counts": counts,
            "selected_category": selected_category,
            "search_query": search_query,
            "categories": Announcement.Category.choices,
        },
    )


@login_required
@require_safe
def announcement_detail(request, pk):
    announcement = get_object_or_404(
        Announcement.objects.select_related("author"),
        pk=pk,
    )
    return render(
        request,
        "announcements/announcement_detail.html",
        {"announcement": announcement},
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def announcement_create(request):
    if not request.user.is_staff:
        raise PermissionDenied

    form = AnnouncementForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        with transaction.atomic():
            announcement = form.save(commit=False)
            announcement.author = request.user
            announcement.save()
            notified = broadcast_announcement(announcement)
            record_activity(
                request.user,
                module=ActivityLog.Module.ANNOUNCEMENTS,
                action=ActivityLog.Action.CREATED,
                target_reference=announcement.title[:120],
                target_url=announcement.get_absolute_url(),
                summary=f"Published {announcement.category} announcement (notified {notified} residents).",
                new_state="Published",
            )
        messages.success(
            request,
            f"Announcement \"{announcement.title}\" was published and delivered to {notified} active resident"
            f"{'' if notified == 1 else 's'}.",
        )
        return redirect("announcements:detail", pk=announcement.pk)
    elif request.method == "POST":
        messages.error(
            request,
            "Please fix the highlighted errors before publishing the announcement.",
        )

    return render(
        request,
        "announcements/announcement_form.html",
        {"form": form, "is_edit": False},
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def announcement_update(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied

    announcement = get_object_or_404(Announcement, pk=pk)
    form = AnnouncementForm(
        request.POST if request.method == "POST" else None,
        instance=announcement,
    )
    if form.is_valid():
        with transaction.atomic():
            updated = form.save()
            record_activity(
                request.user,
                module=ActivityLog.Module.ANNOUNCEMENTS,
                action=ActivityLog.Action.UPDATED,
                target_reference=updated.title[:120],
                target_url=updated.get_absolute_url(),
                summary=f"Updated {updated.category} announcement.",
            )
        messages.success(request, f"Announcement \"{updated.title}\" was updated.")
        return redirect("announcements:detail", pk=updated.pk)
    elif request.method == "POST":
        messages.error(
            request,
            "Please fix the highlighted errors before saving changes to this announcement.",
        )

    return render(
        request,
        "announcements/announcement_form.html",
        {"form": form, "announcement": announcement, "is_edit": True},
    )


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def announcement_delete(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied

    announcement = get_object_or_404(Announcement.objects.select_related("author"), pk=pk)
    if request.method == "POST":
        title = announcement.title
        with transaction.atomic():
            announcement.delete()
            record_activity(
                request.user,
                module=ActivityLog.Module.ANNOUNCEMENTS,
                action=ActivityLog.Action.REMOVED,
                target_reference=title[:120],
                summary=f"Removed {announcement.category} announcement.",
                previous_state="Published",
                new_state="Removed",
            )
        messages.success(request, f"Announcement \"{title}\" was removed.")
        return redirect("announcements:list")

    return render(
        request,
        "announcements/announcement_confirm_delete.html",
        {"announcement": announcement},
    )


@login_required
@require_safe
def notification_list(request):
    base_qs = Notification.objects.filter(recipient=request.user)
    selected_filter = request.GET.get("filter", "all").strip().lower()
    if selected_filter not in VALID_NOTIFICATION_FILTERS:
        selected_filter = "all"

    counts = base_qs.aggregate(
        total_notifications=Count("pk"),
        unread_notifications=Count("pk", filter=Q(is_read=False)),
        read_notifications=Count("pk", filter=Q(is_read=True)),
    )
    filtered_qs = base_qs.filter(is_read=False) if selected_filter == "unread" else base_qs

    return render(
        request,
        "announcements/notification_list.html",
        {
            "notifications": filtered_qs[:100],
            "counts": counts,
            "selected_filter": selected_filter,
        },
    )


@login_required
@require_POST
def notification_mark_read(request, pk):
    notification = get_object_or_404(Notification, pk=pk)
    if notification.recipient_id != request.user.pk:
        raise PermissionDenied

    if not notification.is_read:
        notification.is_read = True
        notification.read_at = timezone.now()
        notification.save(update_fields=["is_read", "read_at"])

    open_target = request.POST.get("open") == "1"
    safe_link = sanitize_internal_link(notification.link_url)
    if open_target and safe_link:
        return redirect(safe_link)
    return redirect("announcements:notifications")


@login_required
@require_POST
def notification_mark_all_read(request):
    now = timezone.now()
    updated = Notification.objects.filter(recipient=request.user, is_read=False).update(
        is_read=True,
        read_at=now,
    )
    if updated:
        messages.success(
            request,
            f"Marked {updated} notification{'' if updated == 1 else 's'} as read.",
        )
    else:
        messages.info(request, "All notifications are already read.")
    return redirect("announcements:notifications")
