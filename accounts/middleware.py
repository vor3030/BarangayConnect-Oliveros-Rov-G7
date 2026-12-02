from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse


def is_admin_portal_user(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and user.is_staff
        and user.is_superuser
    )


PORTAL_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)
ADMIN_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class SecurityHeadersMiddleware:
    """Attach Content-Security-Policy and Permissions-Policy headers to all responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        admin_prefix = f"/{settings.ADMIN_URL_PREFIX}"
        is_admin_path = request.path_info.startswith(admin_prefix)
        response.setdefault("Content-Security-Policy", ADMIN_CSP if is_admin_path else PORTAL_CSP)
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        return response


class RoleBasedAdminMiddleware:
    """Enforce unified login and strict superuser-only RBAC for Django Admin."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        prefix = f"/{settings.ADMIN_URL_PREFIX}"
        bare = prefix.rstrip("/")
        path = request.path_info

        if path == bare or path.startswith(prefix):
            login_paths = {f"{prefix}login", f"{prefix}login/"}
            if not request.user.is_authenticated:
                if path in login_paths:
                    return redirect("login")
                next_target = prefix if path == bare else request.get_full_path()
                return redirect_to_login(next_target, login_url=reverse("login"))

            if not is_admin_portal_user(request.user):
                raise PermissionDenied

            if path in login_paths:
                return redirect("admin:index")

        return self.get_response(request)
