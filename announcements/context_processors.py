from .models import Notification


def unread_notifications(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"unread_notification_count": 0}
    count = Notification.objects.filter(recipient=user, is_read=False).count()
    return {"unread_notification_count": count}
