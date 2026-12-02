from django.urls import path

from . import views

app_name = "announcements"

urlpatterns = [
    path("", views.announcement_list, name="list"),
    path("new/", views.announcement_create, name="create"),
    path("notifications/", views.notification_list, name="notifications"),
    path("notifications/read-all/", views.notification_mark_all_read, name="notifications_read_all"),
    path("notifications/<int:pk>/read/", views.notification_mark_read, name="notification_read"),
    path("<int:pk>/", views.announcement_detail, name="detail"),
    path("<int:pk>/edit/", views.announcement_update, name="update"),
    path("<int:pk>/delete/", views.announcement_delete, name="delete"),
]
