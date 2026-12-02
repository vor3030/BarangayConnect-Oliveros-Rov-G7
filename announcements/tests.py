from unittest.mock import patch

from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from concerns.models import ConcernReport
from concerns.tests import make_test_image_bytes
from documents.models import DocumentRequest

from .models import Announcement, Notification
from .services import sanitize_internal_link


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AnnouncementsAndNotificationsTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False, active=True):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
            is_active=active,
        )

    def make_announcement(self, author, **overrides):
        defaults = {
            "title": "Barangay Hall Extended Office Hours",
            "category": Announcement.Category.SCHEDULE,
            "content": "Barangay hall windows will remain open until 6:00 PM this Friday.",
            "is_pinned": False,
        }
        return Announcement.objects.create(author=author, **(defaults | overrides))

    def test_anonymous_users_redirected_to_login(self):
        staff = self.make_user("staff", staff=True)
        announcement = self.make_announcement(staff)
        resident = self.make_user("maria")
        notif = Notification.objects.create(
            recipient=resident,
            category=Notification.Category.SYSTEM,
            title="Notice",
            message="Hello resident",
        )
        for url in (
            reverse("announcements:list"),
            reverse("announcements:create"),
            reverse("announcements:detail", args=[announcement.pk]),
            reverse("announcements:update", args=[announcement.pk]),
            reverse("announcements:delete", args=[announcement.pk]),
            reverse("announcements:notifications"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

        # POST-only notification actions redirect anonymous to login too
        self.assertRedirects(
            self.client.post(reverse("announcements:notification_read", args=[notif.pk])),
            f"{reverse('login')}?next={reverse('announcements:notification_read', args=[notif.pk])}",
        )

    def test_br04_only_staff_can_post_edit_or_delete_announcements(self):
        staff = self.make_user("staff", staff=True)
        resident = self.make_user("maria")
        announcement = self.make_announcement(staff)

        self.client.force_login(resident)
        # Resident can view list and detail
        self.assertContains(self.client.get(reverse("announcements:list")), announcement.title)
        self.assertContains(
            self.client.get(reverse("announcements:detail", args=[announcement.pk])),
            announcement.content,
        )
        # Resident forbidden from create, update, delete
        for url in (
            reverse("announcements:create"),
            reverse("announcements:update", args=[announcement.pk]),
            reverse("announcements:delete", args=[announcement.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {"title": "Attempt", "content": "Attempted content"}).status_code, 403)

    def test_staff_announcement_crud_and_automatic_resident_broadcast(self):
        staff = self.make_user("staff", staff=True)
        active_res_1 = self.make_user("maria", active=True)
        active_res_2 = self.make_user("jose", active=True)
        inactive_res = self.make_user("inactive", active=False)

        self.client.force_login(staff)
        res = self.client.post(
            reverse("announcements:create"),
            {
                "title": "Free Anti-Rabies Vaccination Drive",
                "category": Announcement.Category.HEALTH_SAFETY,
                "is_pinned": "on",
                "content": "Bring your pets to the Barangay Covered Court on Saturday from 8 AM to 3 PM.",
            },
            follow=True,
        )
        created = Announcement.objects.get(title="Free Anti-Rabies Vaccination Drive")
        self.assertRedirects(res, reverse("announcements:detail", args=[created.pk]))
        self.assertTrue(created.is_pinned)
        self.assertEqual(created.author, staff)

        # Active residents received unread notification; inactive & staff did not
        self.assertEqual(Notification.objects.filter(recipient=active_res_1, is_read=False).count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=active_res_2, is_read=False).count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=inactive_res).count(), 0)
        self.assertEqual(Notification.objects.filter(recipient=staff).count(), 0)

        # Edit announcement
        edit_res = self.client.post(
            reverse("announcements:update", args=[created.pk]),
            {
                "title": "Free Anti-Rabies & Pet Checkup Drive",
                "category": Announcement.Category.HEALTH_SAFETY,
                "is_pinned": "",
                "content": "Updated venue: Barangay Plaza starting 8:00 AM this Saturday.",
            },
        )
        self.assertRedirects(edit_res, reverse("announcements:detail", args=[created.pk]))
        created.refresh_from_db()
        self.assertEqual(created.title, "Free Anti-Rabies & Pet Checkup Drive")
        self.assertFalse(created.is_pinned)

        # Delete announcement
        del_res = self.client.post(reverse("announcements:delete", args=[created.pk]))
        self.assertRedirects(del_res, reverse("announcements:list"))
        self.assertFalse(Announcement.objects.filter(pk=created.pk).exists())

    def test_document_and_concern_status_updates_create_resident_notifications(self):
        staff = self.make_user("staff", staff=True)
        resident = self.make_user("maria")

        doc_request = DocumentRequest.objects.create(
            user=resident,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            purpose="Local employment application",
            copies=1,
        )
        photo = make_test_image_bytes(fmt="JPEG")
        concern = ConcernReport.objects.create(
            user=resident,
            category=ConcernReport.Category.STREETLIGHT,
            location_tag="Purok 2 Corner",
            description="Flickering lamp post near the chapel.",
            photo_data=photo,
            photo_size=len(photo),
        )

        self.client.force_login(staff)
        self.client.post(
            reverse("documents:review", args=[doc_request.pk]),
            {"status": DocumentRequest.Status.APPROVED, "staff_remarks": "Ready at Window 2."},
        )
        self.client.post(
            reverse("concerns:review", args=[concern.pk]),
            {"status": ConcernReport.Status.IN_PROGRESS, "staff_remarks": "Electrician dispatched."},
        )

        notifs = list(Notification.objects.filter(recipient=resident).order_by("id"))
        self.assertEqual(len(notifs), 2)
        self.assertEqual(notifs[0].category, Notification.Category.DOCUMENT)
        self.assertIn(doc_request.reference_code, notifs[0].title)
        self.assertEqual(notifs[0].link_url, doc_request.get_absolute_url())
        self.assertEqual(notifs[1].category, Notification.Category.CONCERN)
        self.assertIn(concern.reference_code, notifs[1].title)
        self.assertEqual(notifs[1].link_url, concern.get_absolute_url())

    def test_notification_ownership_mark_read_mark_all_and_open_redirect_protection(self):
        maria = self.make_user("maria")
        jose = self.make_user("jose")
        n1 = Notification.objects.create(
            recipient=maria,
            category=Notification.Category.SYSTEM,
            title="First alert",
            message="Details for Maria",
            link_url="/announcements/",
        )
        n2 = Notification.objects.create(
            recipient=maria,
            category=Notification.Category.SYSTEM,
            title="External attempt",
            message="Bad link stored",
            link_url="https://evil.example/phish",
        )
        jose_notif = Notification.objects.create(
            recipient=jose,
            category=Notification.Category.SYSTEM,
            title="Jose private alert",
            message="Private message for Jose",
        )

        self.assertEqual(sanitize_internal_link("https://evil.example"), "")
        self.assertEqual(sanitize_internal_link("//evil.example/x"), "")
        self.assertEqual(sanitize_internal_link("javascript:alert(1)"), "")
        self.assertEqual(sanitize_internal_link("/requests/1/"), "/requests/1/")

        self.client.force_login(maria)
        inbox = self.client.get(reverse("announcements:notifications"))
        self.assertContains(inbox, "First alert")
        self.assertNotContains(inbox, "Jose private alert")
        self.assertEqual(inbox.context["unread_notification_count"], 2)

        # Cannot mark another user's notification read
        self.assertEqual(
            self.client.post(reverse("announcements:notification_read", args=[jose_notif.pk])).status_code,
            403,
        )
        # GET rejected on POST-only actions
        self.assertEqual(
            self.client.get(reverse("announcements:notification_read", args=[n1.pk])).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("announcements:notifications_read_all")).status_code,
            405,
        )

        # Open safe internal link marks read & redirects
        res_open = self.client.post(
            reverse("announcements:notification_read", args=[n1.pk]),
            {"open": "1"},
        )
        self.assertRedirects(res_open, "/announcements/")
        n1.refresh_from_db()
        self.assertTrue(n1.is_read)
        self.assertIsNotNone(n1.read_at)

        # Malicious external link falls back to notifications inbox safely
        res_bad = self.client.post(
            reverse("announcements:notification_read", args=[n2.pk]),
            {"open": "1"},
        )
        self.assertRedirects(res_bad, reverse("announcements:notifications"))

        # Mark all read
        Notification.objects.create(
            recipient=maria,
            category=Notification.Category.ANNOUNCEMENT,
            title="Another unread",
            message="Reminder",
        )
        mark_all = self.client.post(reverse("announcements:notifications_read_all"))
        self.assertRedirects(mark_all, reverse("announcements:notifications"))
        self.assertEqual(Notification.objects.filter(recipient=maria, is_read=False).count(), 0)

    def test_validation_csrf_xss_constraints_atomicity_and_query_counts(self):
        staff = self.make_user("staff", staff=True)
        resident = self.make_user("maria")

        # Form validation rejects blank/too-short inputs
        self.client.force_login(staff)
        bad_form = self.client.post(
            reverse("announcements:create"),
            {"title": "hi", "category": Announcement.Category.GENERAL, "content": "short"},
        )
        self.assertEqual(bad_form.status_code, 200)
        self.assertIn("title", bad_form.context["form"].errors)
        self.assertIn("content", bad_form.context["form"].errors)

        # XSS escaping
        xss_notice = self.make_announcement(
            staff,
            title='<script>alert("title")</script> Water Advisory',
            content='<img src=x onerror=alert("body")> Scheduled maintenance tomorrow.',
        )
        self.client.force_login(resident)
        detail = self.client.get(reverse("announcements:detail", args=[xss_notice.pk]))
        self.assertNotContains(detail, '<script>alert("title")</script>')
        self.assertContains(detail, "&lt;script&gt;alert(&quot;title&quot;)&lt;/script&gt;")

        # CSRF enforced
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(staff)
        self.assertEqual(
            csrf_client.post(
                reverse("announcements:create"),
                {"title": "Valid Headline", "category": Announcement.Category.GENERAL, "content": "Valid announcement content here."},
            ).status_code,
            403,
        )
        csrf_client.force_login(resident)
        self.assertEqual(
            csrf_client.post(reverse("announcements:notifications_read_all")).status_code,
            403,
        )

        # DB CheckConstraints
        for bad in (
            {"title": ""},
            {"content": ""},
            {"category": "BogusCategory"},
        ):
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    self.make_announcement(staff, **bad)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Notification.objects.create(
                    recipient=resident,
                    category=Notification.Category.SYSTEM,
                    title="Invalid state",
                    message="Has read_at without is_read",
                    is_read=False,
                    read_at=timezone.now(),
                )

        # Atomic rollback when broadcast fails
        self.client.force_login(staff)
        with patch(
            "announcements.views.broadcast_announcement",
            side_effect=RuntimeError("Simulated broadcast failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("announcements:create"),
                    {
                        "title": "Rollback Test Notice",
                        "category": Announcement.Category.GENERAL,
                        "content": "This announcement should roll back completely on error.",
                    },
                )
        self.assertFalse(Announcement.objects.filter(title="Rollback Test Notice").exists())

        # N+1 check on announcements feed & notifications inbox
        for idx in range(5):
            self.make_announcement(staff, title=f"Barangay Notice #{idx}")
            Notification.objects.create(
                recipient=resident,
                category=Notification.Category.ANNOUNCEMENT,
                title=f"Alert #{idx}",
                message="Alert body text.",
            )

        self.client.force_login(resident)
        with CaptureQueriesContext(connection) as feed_queries:
            res_feed = self.client.get(reverse("announcements:list"))
        self.assertEqual(res_feed.status_code, 200)
        self.assertLessEqual(len(feed_queries), 6)

        with CaptureQueriesContext(connection) as notif_queries:
            res_notif = self.client.get(reverse("announcements:notifications"))
        self.assertEqual(res_notif.status_code, 200)
        self.assertLessEqual(len(notif_queries), 6)
