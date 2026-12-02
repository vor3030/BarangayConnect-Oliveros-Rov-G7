from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from accounts.views import healthz

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path(settings.ADMIN_URL_PREFIX, admin.site.urls),
    path("requests/", include("documents.urls")),
    path("concerns/", include("concerns.urls")),
    path("announcements/", include("announcements.urls")),
    path("records/", include("records.urls")),
    path("analytics/", include("analytics.urls")),
    path("", include("accounts.urls")),
]
