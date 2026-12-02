from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.forms.utils import ErrorDict
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from announcements.models import Announcement
from concerns.models import ConcernReport
from concerns.views import summarize_concerns
from documents.models import DocumentRequest
from documents.views import summarize_requests
from records.models import ActivityLog
from records.services import record_activity

from .forms import LoginForm, ProfileForm, RegistrationForm
from .models import ProfilePhoto, User
from .throttling import (
    is_login_throttled,
    is_registration_throttled,
    record_failed_login,
    record_registration_attempt,
    reset_login_throttle,
)


@require_safe
def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


def _attach_non_field_error(form, message):
    form._errors = ErrorDict({NON_FIELD_ERRORS: form.error_class([message])})
    return form


class AccountLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        identifier = request.POST.get("username", "")
        if is_login_throttled(request, identifier):
            form = _attach_non_field_error(
                self.get_form(),
                "Too many failed sign-in attempts. Please wait a few minutes and try again.",
            )
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        reset_login_throttle(self.request, self.request.POST.get("username", ""))
        return super().form_valid(form)

    def form_invalid(self, form):
        record_failed_login(self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)

    def get_success_url(self):
        redirect_to = self.get_redirect_url()
        admin_prefix = f"/{settings.ADMIN_URL_PREFIX}"
        if redirect_to and redirect_to.startswith(admin_prefix) and self.request.user.is_superuser:
            return redirect_to
        return reverse("dashboard")


@require_safe
def portfolio_showcase(request):
    return render(
        request,
        "accounts/portfolio_showcase.html",
        {
            "is_showcase": True,
            "document_types": DocumentRequest.DocumentType.choices,
        },
    )


def save_account_form(form):
    try:
        with transaction.atomic():
            account = form.save(commit=False)
            if account._state.adding:
                account.save()
            else:
                account.save(
                    update_fields=[name for name in form.changed_data if name in form.Meta.fields]
                )
    except IntegrityError as error:
        constraint = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
        error_text = str(error).lower()
        if constraint in {"accounts_email_ci_unique", "accounts_user_email_key"} or (
            "accounts_user.email" in error_text or "accounts_email_ci_unique" in error_text
        ):
            form.add_error("email", "An account already uses this email address.")
        elif constraint in {"accounts_username_ci_unique", "accounts_user_username_key"} or (
            "accounts_user.username" in error_text or "accounts_username_ci_unique" in error_text
        ):
            form.add_error("username", "This username is already taken.")
        else:
            raise
        return False
    return True


@require_http_methods(["GET", "HEAD", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if request.method == "POST":
        if request.POST.get("website", "").strip():
            form = _attach_non_field_error(
                RegistrationForm(),
                "Registration could not be processed. Please try again.",
            )
            return render(request, "accounts/register.html", {"form": form}, status=400)
        if is_registration_throttled(request):
            form = _attach_non_field_error(
                RegistrationForm(request.POST),
                "Too many registration attempts from this network. Please wait a few minutes and try again.",
            )
            return render(request, "accounts/register.html", {"form": form}, status=429)

    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if form.is_valid() and save_account_form(form):
        record_registration_attempt(request)
        new_account = form.instance
        record_activity(
            new_account,
            module=ActivityLog.Module.ACCOUNTS,
            action=ActivityLog.Action.REGISTERED,
            target_reference=new_account.username,
            summary=f"Resident account registered ({new_account.email}).",
            new_state="Active",
        )
        messages.success(request, "Your account was created. Sign in with your email or username.")
        return redirect("login")
    return render(request, "accounts/register.html", {"form": form})


@login_required
@require_safe
def dashboard(request):
    return redirect("admin_dashboard" if request.user.is_staff else "resident_dashboard")


@login_required
@require_safe
def resident_dashboard(request):
    if request.user.is_staff:
        raise PermissionDenied
    resident_requests = DocumentRequest.objects.filter(user=request.user).select_related(
        "reviewed_by"
    )
    resident_concerns = (
        ConcernReport.objects.filter(user=request.user)
        .select_related("reviewed_by")
        .defer("photo_data")
    )
    context = {
        **profile_overview(request.user),
        "request_counts": summarize_requests(resident_requests),
        "recent_requests": resident_requests[:4],
        "concern_counts": summarize_concerns(resident_concerns),
        "recent_concerns": resident_concerns[:3],
        "latest_announcements": Announcement.objects.select_related("author")[:2],
    }
    return render(request, "accounts/resident_dashboard.html", context)


def profile_overview(user):
    completed = sum(bool(getattr(user, field)) for field in ("full_name", "username", "email", "contact_number"))
    return {"profile_completed_fields": completed, "profile_completion": completed * 25}


@login_required
@require_safe
def admin_dashboard(request):
    if not request.user.is_staff:
        raise PermissionDenied
    counts = User.objects.filter(is_staff=False).aggregate(
        active_residents=Count("pk", filter=Q(is_active=True)),
        inactive_residents=Count("pk", filter=Q(is_active=False)),
    )
    all_requests = DocumentRequest.objects.select_related("user", "reviewed_by")
    context = {
        **counts,
        "request_counts": summarize_requests(all_requests),
        "concern_counts": summarize_concerns(ConcernReport.objects.all()),
        "pending_queue": all_requests.filter(status=DocumentRequest.Status.PENDING).order_by(
            "created_at", "id"
        )[:5],
    }
    return render(request, "accounts/admin_dashboard.html", context)


@login_required
@require_safe
def profile(request):
    return render(
        request,
        "accounts/profile.html",
        {"has_profile_photo": ProfilePhoto.objects.filter(user=request.user).exists()},
    )


@login_required
@require_safe
@never_cache
def profile_photo(request):
    image = ProfilePhoto.objects.filter(user=request.user).values_list("image", flat=True).first()
    if image is None:
        raise Http404
    return HttpResponse(bytes(image), content_type="image/jpeg")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_profile(request):
    form = ProfileForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        instance=request.user,
    )
    if form.is_valid():
        with transaction.atomic():
            if save_account_form(form):
                photo = form.cleaned_data["photo"]
                if photo is False:
                    ProfilePhoto.objects.filter(user=request.user).delete()
                elif photo is not None:
                    ProfilePhoto.objects.update_or_create(
                        user=request.user, defaults={"image": photo}
                    )
                record_activity(
                    request.user,
                    module=ActivityLog.Module.ACCOUNTS,
                    action=ActivityLog.Action.UPDATED,
                    target_reference=request.user.username,
                    summary="Updated account profile details.",
                )
                messages.success(request, "Your profile was updated.")
                return redirect("profile")
    return render(
        request,
        "accounts/edit_profile.html",
        {
            "form": form,
            "has_profile_photo": ProfilePhoto.objects.filter(user=request.user).exists(),
        },
    )
