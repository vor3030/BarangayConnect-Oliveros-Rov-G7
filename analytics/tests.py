import csv
from datetime import timedelta
from io import StringIO

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from announcements.models import Announcement
from concerns.models import ConcernReport
from concerns.tests import make_test_image_bytes
from documents.models import DocumentRequest


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ReportingAndAnalyticsTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False, active=True, days_ago=0):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
            is_active=active,
        )
        if days_ago:
            User.objects.filter(pk=user.pk).update(
                date_joined=timezone.now() - timedelta(days=days_ago)
            )
            user.refresh_from_db()
        return user

    def test_br06_analytics_and_export_restricted_strictly_to_staff(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)

        # Anonymous redirected to login
        for url in (reverse("analytics:dashboard"), reverse("analytics:export_csv")):
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

        # Resident strictly blocked with 403
        self.client.force_login(resident)
        for url in (reverse("analytics:dashboard"), reverse("analytics:export_csv")):
            self.assertEqual(self.client.get(url).status_code, 403)

        # Staff allowed on GET, rejected on POST (405)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("analytics:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("analytics:export_csv")).status_code, 200)
        self.assertEqual(self.client.post(reverse("analytics:dashboard")).status_code, 405)
        self.assertEqual(self.client.post(reverse("analytics:export_csv")).status_code, 405)

    def test_empty_dataset_renders_cleanly_without_division_by_zero(self):
        staff = self.make_user("staff", staff=True)
        self.client.force_login(staff)

        res = self.client.get(reverse("analytics:dashboard"))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context["doc_totals"]["total"], 0)
        self.assertEqual(res.context["doc_completion_rate"], 0.0)
        self.assertEqual(res.context["concern_totals"]["total"], 0)
        self.assertEqual(res.context["avg_resolution_display"], "No resolved data")

    def test_document_volume_turnaround_time_registration_trend_and_period_filtering(self):
        staff = self.make_user("staff", staff=True)
        res1 = self.make_user("maria", days_ago=5)
        res2 = self.make_user("jose", days_ago=45)
        self.make_user("inactive", active=False, days_ago=10)

        now = timezone.now()

        # Document requests: 2 recent (1 completed, 1 pending) + 1 older (60 days ago, completed)
        DocumentRequest.objects.create(
            user=res1,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            purpose="Local employment",
            copies=1,
            status=DocumentRequest.Status.COMPLETED,
        )
        DocumentRequest.objects.create(
            user=res1,
            document_type=DocumentRequest.DocumentType.INDIGENCY,
            purpose="Medical assistance",
            copies=1,
            status=DocumentRequest.Status.PENDING,
        )
        old_doc = DocumentRequest.objects.create(
            user=res2,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            purpose="Older employment",
            copies=1,
            status=DocumentRequest.Status.COMPLETED,
        )
        DocumentRequest.objects.filter(pk=old_doc.pk).update(created_at=now - timedelta(days=60))

        # Concerns: 2 resolved (4 hrs and 8 hrs -> avg 6.0 hrs) + 1 pending
        photo = make_test_image_bytes(fmt="JPEG")
        c1 = ConcernReport.objects.create(
            user=res1,
            category=ConcernReport.Category.STREETLIGHT,
            location_tag="Purok 1",
            description="Dark corner lamp post needs bulb replacement.",
            photo_data=photo,
            photo_size=len(photo),
            status=ConcernReport.Status.RESOLVED,
            resolved_at=now,
        )
        ConcernReport.objects.filter(pk=c1.pk).update(
            created_at=now - timedelta(hours=4),
            resolved_at=now,
        )

        c2 = ConcernReport.objects.create(
            user=res2,
            category=ConcernReport.Category.DRAINAGE,
            location_tag="Purok 2",
            description="Flooding canal along main road during rain.",
            photo_data=photo,
            photo_size=len(photo),
            status=ConcernReport.Status.RESOLVED,
            resolved_at=now,
        )
        ConcernReport.objects.filter(pk=c2.pk).update(
            created_at=now - timedelta(hours=8),
            resolved_at=now,
        )

        ConcernReport.objects.create(
            user=res1,
            category=ConcernReport.Category.WASTE,
            location_tag="Purok 3",
            description="Uncollected trash bags near elementary school gate.",
            photo_data=photo,
            photo_size=len(photo),
            status=ConcernReport.Status.PENDING,
        )

        Announcement.objects.create(
            author=staff,
            title="Barangay Assembly Schedule",
            category=Announcement.Category.EVENT,
            content="Quarterly assembly this Sunday at 9:00 AM.",
        )

        self.client.force_login(staff)

        # All time metrics
        res_all = self.client.get(reverse("analytics:dashboard"))
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(res_all.context["doc_totals"]["total"], 3)
        self.assertEqual(res_all.context["doc_completion_rate"], 66.7)
        self.assertEqual(res_all.context["concern_totals"]["total"], 3)
        self.assertEqual(res_all.context["resolved_sample_count"], 2)
        self.assertAlmostEqual(res_all.context["avg_resolution_hours"], 6.0, places=1)
        self.assertEqual(res_all.context["avg_resolution_display"], "6.0 hrs")
        self.assertEqual(res_all.context["fastest_resolution_display"], "4.0 hrs")
        self.assertEqual(res_all.context["slowest_resolution_display"], "8.0 hrs")
        self.assertEqual(res_all.context["resident_totals"]["total"], 3)
        self.assertEqual(res_all.context["resident_totals"]["active"], 2)
        self.assertEqual(len(res_all.context["registration_trend_rows"]), 6)
        self.assertContains(res_all, 'id="analytics-chart-data"')

        # 30-day filter excludes 60-day-old doc & 45-day-old registration
        res_30 = self.client.get(reverse("analytics:dashboard"), {"period": "30d"})
        self.assertEqual(res_30.context["selected_period"], "30d")
        self.assertEqual(res_30.context["doc_totals"]["total"], 2)
        self.assertEqual(res_30.context["new_residents_in_period"], 2)

        # Invalid period safely falls back to all without XSS
        res_bad = self.client.get(reverse("analytics:dashboard"), {"period": "<script>alert(1)</script>"})
        self.assertEqual(res_bad.status_code, 200)
        self.assertEqual(res_bad.context["selected_period"], "all")
        self.assertNotContains(res_bad, "<script>alert(1)</script>")

        # CSV export includes summary tables with safe headers
        csv_res = self.client.get(reverse("analytics:export_csv"), {"period": "all"})
        self.assertEqual(csv_res.status_code, 200)
        self.assertEqual(csv_res["X-Content-Type-Options"], "nosniff")
        rows = list(csv.reader(StringIO(csv_res.content.decode("utf-8"))))
        flat = "\n".join(",".join(r) for r in rows)
        self.assertIn("Total Document Requests,3", flat)
        self.assertIn("Average Concern Resolution Time,6.0 hrs", flat)
        self.assertIn("Barangay Clearance,2", flat)

        # Constant query budget check (zero N+1)
        with CaptureQueriesContext(connection) as analytics_queries:
            self.client.get(reverse("analytics:dashboard"))
        self.assertLessEqual(len(analytics_queries), 12)
