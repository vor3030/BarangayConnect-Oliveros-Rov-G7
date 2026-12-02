from django.urls import path

from . import views

app_name = "concerns"

urlpatterns = [
    path("", views.concern_list, name="list"),
    path("new/", views.concern_create, name="create"),
    path("manage/", views.admin_concern_list, name="manage_list"),
    path("<int:pk>/", views.concern_detail, name="detail"),
    path("<int:pk>/photo/", views.concern_photo, name="photo"),
    path("<int:pk>/edit/", views.concern_update, name="update"),
    path("<int:pk>/delete/", views.concern_delete, name="delete"),
    path("<int:pk>/review/", views.admin_concern_review, name="review"),
    path("<int:pk>/remove/", views.admin_concern_delete, name="admin_delete"),
]
