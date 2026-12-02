from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("requests/", include("documents.urls")),
    path("concerns/", include("concerns.urls")),
    path("", include("accounts.urls")),
]
