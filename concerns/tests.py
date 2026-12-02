from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User

from .models import ConcernReport, ConcernReportLog


def make_test_image_bytes(color=(128, 0, 0), size=(64, 64), fmt="PNG"):
    buffer = BytesIO()
    image = Image.new("RGB", size, color=color)
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def make_uploaded_photo(name="concern.png", content_type="image/png", color=(128, 0, 0), size=(64, 64)):
    return SimpleUploadedFile(
        name=name,
        content=make_test_image_bytes(color=color, size=size),
        content_type=content_type,
    )


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ConcernReportTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
        )

    def make_report(self, user, **overrides):
        photo = overrides.pop("photo_data", make_test_image_bytes(fmt="JPEG"))
        defaults = {
            "category": ConcernReport.Category.STREETLIGHT,
            "location_tag": "Purok 3, Corner Rizal St.",
            "description": "Broken streetlight near the corner makes the sidewalk dark at night.",
            "status": ConcernReport.Status.PENDING,
            "photo_data": photo,
            "photo_size": len(photo),
        }
        report = ConcernReport.objects.create(user=user, **(defaults | overrides))
        if not report.photo_url:
            report.photo_url = reverse("concerns:photo", args=[report.pk])
            report.save(update_fields=["photo_url"])
        return report

    def test_anonymous_users_are_redirected_to_login_br01(self):
        resident = self.make_user("maria")
        report = self.make_report(resident)
        for url in (
            reverse("concerns:list"),
            reverse("concerns:create"),
            reverse("concerns:detail", args=[report.pk]),
            reverse("concerns:photo", args=[report.pk]),
            reverse("concerns:update", args=[report.pk]),
            reverse("concerns:delete", args=[report.pk]),
            reverse("concerns:manage_list"),
            reverse("concerns:review", args=[report.pk]),
            reverse("concerns:admin_delete", args=[report.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_resident_can_create_concern_defaulting_to_pending_with_sanitized_photo(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)

        response = self.client.post(
            reverse("concerns:create"),
            {
                "category": ConcernReport.Category.DRAINAGE,
                "location_tag": "  Purok 4   Main Canal  ",
                "description": "Clogged storm drain causes knee-deep flooding during heavy rain.",
                "photo": make_uploaded_photo("drain.png"),
                "status": ConcernReport.Status.RESOLVED,
            },
            follow=True,
        )
        created = ConcernReport.objects.get(user=resident)
        self.assertRedirects(response, reverse("concerns:detail", args=[created.pk]))
        self.assertEqual(created.status, ConcernReport.Status.PENDING)
        self.assertIsNone(created.resolved_at)
        self.assertEqual(created.location_tag, "Purok 4 Main Canal")
        self.assertEqual(created.photo_url, reverse("concerns:photo", args=[created.pk]))
        self.assertGreater(created.photo_size, 0)
        self.assertContains(response, created.reference_code)
        self.assertEqual(ConcernReportLog.objects.filter(report=created).count(), 1)

        photo_res = self.client.get(reverse("concerns:photo", args=[created.pk]))
        self.assertEqual(photo_res.status_code, 200)
        self.assertEqual(photo_res["Content-Type"], "image/jpeg")
        self.assertEqual(photo_res["X-Content-Type-Options"], "nosniff")
        with Image.open(BytesIO(photo_res.content)) as rendered_img:
            self.assertEqual(rendered_img.format, "JPEG")

    def test_br02_requires_description_photo_and_location_tag_and_rejects_bad_uploads(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)

        missing_all = self.client.post(
            reverse("concerns:create"),
            {"category": "", "location_tag": "  ", "description": "short"},
        )
        self.assertEqual(missing_all.status_code, 200)
        for field in ("category", "location_tag", "description", "photo"):
            self.assertIn(field, missing_all.context["form"].errors)
        self.assertEqual(ConcernReport.objects.count(), 0)

        fake_photo = SimpleUploadedFile(
            "payload.jpg",
            b"<script>alert('xss')</script>",
            content_type="image/jpeg",
        )
        bad_image_res = self.client.post(
            reverse("concerns:create"),
            {
                "category": ConcernReport.Category.SAFETY,
                "location_tag": "Purok 2 Market Entrance",
                "description": "Loose electrical wire hanging low near market stalls.",
                "photo": fake_photo,
            },
        )
        self.assertEqual(bad_image_res.status_code, 200)
        self.assertIn("photo", bad_image_res.context["form"].errors)
        self.assertEqual(ConcernReport.objects.count(), 0)

        oversized = SimpleUploadedFile(
            "huge.jpg",
            b"0" * (5 * 1024 * 1024 + 10),
            content_type="image/jpeg",
        )
        oversized_res = self.client.post(
            reverse("concerns:create"),
            {
                "category": ConcernReport.Category.SAFETY,
                "location_tag": "Purok 2 Market Entrance",
                "description": "Loose electrical wire hanging low near market stalls.",
                "photo": oversized,
            },
        )
        self.assertEqual(oversized_res.status_code, 200)
        self.assertIn("photo", oversized_res.context["form"].errors)

    def test_br05_resident_only_views_and_modifies_own_concerns_including_photo(self):
        maria = self.make_user("maria")
        jose = self.make_user("jose")
        maria_report = self.make_report(maria, location_tag="Maria Street Corner")
        jose_report = self.make_report(jose, location_tag="Jose Alleyway Drain")

        self.client.force_login(maria)
        list_res = self.client.get(reverse("concerns:list"))
        self.assertContains(list_res, "Maria Street Corner")
        self.assertNotContains(list_res, "Jose Alleyway Drain")

        for url in (
            reverse("concerns:detail", args=[jose_report.pk]),
            reverse("concerns:photo", args=[jose_report.pk]),
            reverse("concerns:update", args=[jose_report.pk]),
            reverse("concerns:delete", args=[jose_report.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_resident_edit_preserves_or_replaces_photo_and_locks_after_in_progress(self):
        resident = self.make_user("maria")
        report = self.make_report(resident)
        original_size = report.photo_size
        self.client.force_login(resident)

        # Edit without uploading a new photo keeps original photo
        res = self.client.post(
            reverse("concerns:update", args=[report.pk]),
            {
                "category": ConcernReport.Category.ROAD,
                "location_tag": "Purok 3 Updated Landmark",
                "description": "Updated description of the damaged concrete pavement near corner.",
            },
        )
        self.assertRedirects(res, reverse("concerns:detail", args=[report.pk]))
        report.refresh_from_db()
        self.assertEqual(report.location_tag, "Purok 3 Updated Landmark")
        self.assertEqual(report.photo_size, original_size)

        # Edit with a replacement photo updates binary bytes
        new_photo = make_uploaded_photo("replacement.png", color=(0, 128, 0), size=(200, 120))
        res2 = self.client.post(
            reverse("concerns:update", args=[report.pk]),
            {
                "category": ConcernReport.Category.ROAD,
                "location_tag": "Purok 3 Updated Landmark",
                "description": "Updated description of the damaged concrete pavement near corner.",
                "photo": new_photo,
            },
        )
        self.assertRedirects(res2, reverse("concerns:detail", args=[report.pk]))
        report.refresh_from_db()
        self.assertNotEqual(report.photo_size, original_size)

        # Lock edit & delete once In Progress
        report.status = ConcernReport.Status.IN_PROGRESS
        report.save(update_fields=["status"])
        self.assertRedirects(
            self.client.get(reverse("concerns:update", args=[report.pk])),
            reverse("concerns:detail", args=[report.pk]),
        )
        self.assertRedirects(
            self.client.post(reverse("concerns:delete", args=[report.pk])),
            reverse("concerns:detail", args=[report.pk]),
        )
        self.assertTrue(ConcernReport.objects.filter(pk=report.pk).exists())

    def test_resident_can_cancel_pending_concern(self):
        resident = self.make_user("maria")
        report = self.make_report(resident)
        self.client.force_login(resident)

        res = self.client.post(reverse("concerns:delete", args=[report.pk]), follow=True)
        self.assertRedirects(res, reverse("concerns:list"))
        self.assertFalse(ConcernReport.objects.filter(pk=report.pk).exists())

    def test_br04_and_br07_staff_workflow_transitions_and_resolved_at_timestamp(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        report = self.make_report(resident)

        # Resident cannot access staff routes
        self.client.force_login(resident)
        for url in (
            reverse("concerns:manage_list"),
            reverse("concerns:review", args=[report.pk]),
            reverse("concerns:admin_delete", args=[report.pk]),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)

        # Staff redirected from resident list and forbidden from resident create/edit/delete
        self.client.force_login(staff)
        self.assertRedirects(self.client.get(reverse("concerns:list")), reverse("concerns:manage_list"))
        self.assertEqual(self.client.get(reverse("concerns:create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("concerns:update", args=[report.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("concerns:delete", args=[report.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("concerns:photo", args=[report.pk])).status_code, 200)

        # Pending -> In Progress (resolved_at remains None)
        step1 = self.client.post(
            reverse("concerns:review", args=[report.pk]),
            {
                "status": ConcernReport.Status.IN_PROGRESS,
                "staff_remarks": "Dispatched maintenance team to inspect the lamp post.",
            },
        )
        self.assertRedirects(step1, reverse("concerns:review", args=[report.pk]))
        report.refresh_from_db()
        self.assertEqual(report.status, ConcernReport.Status.IN_PROGRESS)
        self.assertEqual(report.reviewed_by, staff)
        self.assertIsNone(report.resolved_at)

        # In Progress -> Resolved (sets resolved_at)
        step2 = self.client.post(
            reverse("concerns:review", args=[report.pk]),
            {
                "status": ConcernReport.Status.RESOLVED,
                "staff_remarks": "Replaced LED bulb and tested streetlight at dusk.",
            },
        )
        self.assertRedirects(step2, reverse("concerns:review", args=[report.pk]))
        report.refresh_from_db()
        self.assertEqual(report.status, ConcernReport.Status.RESOLVED)
        self.assertIsNotNone(report.resolved_at)
        self.assertEqual(ConcernReportLog.objects.filter(report=report).count(), 2)

        # Resolved is terminal — cannot revert to Pending
        revert = self.client.post(
            reverse("concerns:review", args=[report.pk]),
            {"status": ConcernReport.Status.PENDING, "staff_remarks": "Revert"},
        )
        self.assertRedirects(revert, reverse("concerns:review", args=[report.pk]))
        report.refresh_from_db()
        self.assertEqual(report.status, ConcernReport.Status.RESOLVED)

        # Resolved report cannot be deleted by staff
        self.assertRedirects(
            self.client.post(reverse("concerns:admin_delete", args=[report.pk])),
            reverse("concerns:review", args=[report.pk]),
        )
        self.assertTrue(ConcernReport.objects.filter(pk=report.pk).exists())

    def test_dismissal_requires_remarks_and_allows_staff_removal(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        report = self.make_report(resident)
        self.client.force_login(staff)

        missing_remarks = self.client.post(
            reverse("concerns:review", args=[report.pk]),
            {"status": ConcernReport.Status.DISMISSED, "staff_remarks": "no"},
        )
        self.assertEqual(missing_remarks.status_code, 200)
        self.assertIn("staff_remarks", missing_remarks.context["form"].errors)

        dismissed = self.client.post(
            reverse("concerns:review", args=[report.pk]),
            {
                "status": ConcernReport.Status.DISMISSED,
                "staff_remarks": "Duplicate submission already tracked under another report.",
            },
        )
        self.assertRedirects(dismissed, reverse("concerns:review", args=[report.pk]))
        report.refresh_from_db()
        self.assertEqual(report.status, ConcernReport.Status.DISMISSED)
        self.assertIsNone(report.resolved_at)

        removed = self.client.post(reverse("concerns:admin_delete", args=[report.pk]))
        self.assertRedirects(removed, reverse("concerns:manage_list"))
        self.assertFalse(ConcernReport.objects.filter(pk=report.pk).exists())

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "localhost"])
    def test_nonexistent_concern_ids_render_custom_404(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)
        for url in (
            reverse("concerns:detail", args=[999999]),
            reverse("concerns:photo", args=[999999]),
            reverse("concerns:update", args=[999999]),
            reverse("concerns:delete", args=[999999]),
        ):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 404)
            self.assertContains(res, "Error 404", status_code=404)

    def test_oversized_search_pk_csrf_xss_methods_constraints_atomicity_and_queries(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        xss_report = self.make_report(
            resident,
            location_tag='<script>alert("loc")</script> Purok 1',
            description='<img src=x onerror=alert("desc")> Broken drainage grate.',
            staff_remarks='<b>unsafe</b><script>alert("rem")</script>',
        )

        # Oversized numeric search and RPT match
        self.client.force_login(resident)
        for q in ("99999999999999999999999999999", "RPT-2026-999999999999999999999", "RPT-bad"):
            self.assertEqual(self.client.get(reverse("concerns:list"), {"q": q}).status_code, 200)
        matched = self.client.get(reverse("concerns:list"), {"q": xss_report.reference_code})
        self.assertContains(matched, xss_report.reference_code)

        # XSS escaping
        detail_res = self.client.get(reverse("concerns:detail", args=[xss_report.pk]))
        self.assertNotContains(detail_res, '<script>alert("loc")</script>')
        self.assertContains(detail_res, "&lt;script&gt;alert(&quot;loc&quot;)&lt;/script&gt;")

        # Unsupported HTTP methods rejected with 405
        self.assertEqual(self.client.post(reverse("concerns:list")).status_code, 405)
        self.assertEqual(self.client.post(reverse("concerns:detail", args=[xss_report.pk])).status_code, 405)
        self.assertEqual(self.client.delete(reverse("concerns:delete", args=[xss_report.pk])).status_code, 405)

        # CSRF enforced
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(resident)
        self.assertEqual(
            csrf_client.post(reverse("concerns:delete", args=[xss_report.pk])).status_code,
            403,
        )
        csrf_client.force_login(staff)
        self.assertEqual(
            csrf_client.post(
                reverse("concerns:review", args=[xss_report.pk]),
                {"status": ConcernReport.Status.IN_PROGRESS, "staff_remarks": "Testing"},
            ).status_code,
            403,
        )

        # DB CheckConstraints enforced directly
        for bad_kwargs in (
            {"status": "InvalidStatus"},
            {"category": "InvalidCategory"},
            {"description": ""},
            {"location_tag": ""},
            {"photo_data": b""},
            {"status": ConcernReport.Status.PENDING, "resolved_at": timezone.now()},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self.make_report(resident, **bad_kwargs)

        # Atomic rollback on log creation failure
        self.client.force_login(staff)
        with patch(
            "concerns.views.ConcernReportLog.objects.create",
            side_effect=RuntimeError("Simulated log failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("concerns:review", args=[xss_report.pk]),
                    {"status": ConcernReport.Status.IN_PROGRESS, "staff_remarks": "Dispatched."},
                )
        xss_report.refresh_from_db()
        self.assertEqual(xss_report.status, ConcernReport.Status.PENDING)

        # N+1 query check with multiple reporters
        for idx in range(5):
            u = self.make_user(f"reporter{idx}")
            self.make_report(u, location_tag=f"Purok {idx + 1} Main Rd", reviewed_by=staff)

        with CaptureQueriesContext(connection) as staff_queries:
            queue_res = self.client.get(reverse("concerns:manage_list"))
        self.assertEqual(queue_res.status_code, 200)
        self.assertLessEqual(len(staff_queries), 6)
        self.assertFalse(any("photo_data" in q["sql"] for q in staff_queries))
