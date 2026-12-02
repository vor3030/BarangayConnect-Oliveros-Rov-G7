from django.contrib.auth import get_user_model

from .models import Notification


def sanitize_internal_link(link_url):
    """Allow only safe relative internal application paths."""
    cleaned = (link_url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("/") and not cleaned.startswith("//") and "\\" not in cleaned:
        return cleaned[:255]
    return ""


def notify_user(recipient, *, category, title, message, link_url=""):
    if recipient is None:
        return None
    clean_title = " ".join((title or "").replace("\x00", "").split())[:150]
    clean_message = " ".join((message or "").replace("\x00", "").split())[:500]
    if not clean_title or not clean_message:
        return None
    return Notification.objects.create(
        recipient=recipient,
        category=category,
        title=clean_title,
        message=clean_message,
        link_url=sanitize_internal_link(link_url),
    )


def broadcast_announcement(announcement):
    User = get_user_model()
    recipients = User.objects.filter(is_active=True, is_staff=False).only("pk")
    excerpt = " ".join(announcement.content.split())
    if len(excerpt) > 180:
        excerpt = f"{excerpt[:177]}..."
    link = sanitize_internal_link(announcement.get_absolute_url())
    title = f"New announcement: {announcement.title}"[:150]
    message = f"[{announcement.category}] {excerpt}"[:500]
    notifications = [
        Notification(
            recipient=recipient,
            category=Notification.Category.ANNOUNCEMENT,
            title=title,
            message=message,
            link_url=link,
        )
        for recipient in recipients
    ]
    if notifications:
        Notification.objects.bulk_create(notifications, batch_size=500)
    return len(notifications)
