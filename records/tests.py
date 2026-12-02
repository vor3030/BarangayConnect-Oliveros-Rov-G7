import csv
from io import StringIO

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.models import User
from announcements.models import Announcement
from concerns.models import ConcernReport
from concerns.tests import make_uploaded_photo
from documents.models import DocumentRequest

from .models import ActivityLog
from .services import record_activity


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecordsAndHistoryLogTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
        )

    def test_access_control_restricts_records_and_csv_export_to_staff(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)

        # Anonymous redirected to login
        for url in (reverse("records:list"), reverse("records:export_csv")):
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

        # Resident gets 403
        self.client.force_login(resident)
        for url in (reverse("records:list"), reverse("records:export_csv")):
            self.assertEqual(self.client.get(url).status_code, 403)

        # Staff gets 200; POST rejected with 405
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("records:list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("records:export_csv")).status_code, 200)
        self.assertEqual(self.client.post(reverse("records:list")).status_code, 405)
        self.assertEqual(self.client.post(reverse("records:export_csv")).status_code, 405)

    def test_end_to_end_transactions_automatically_record_activity_across_all_modules(self):
        staff = self.make_user("staff", staff=True)

        # 1. Resident registration creates Accounts / Registered entry
        self.client.post(
            reverse("register"),
            {
                "full_name": "Elena Reyes",
                "username": "elena.reyes",
                "email": "elena@example.com",
                "contact_number": "09171234567",
                "password1": self.password,
                "password2": self.password,
            },
        )
        resident = User.objects.get(username="elena.reyes")
        self.assertTrue(
            ActivityLog.objects.filter(
                module=ActivityLog.Module.ACCOUNTS,
                action=ActivityLog.Action.REGISTERED,
                target_reference="elena.reyes",
            ).exists()
        )

        # 2. Resident submits document request & concern report
        self.client.force_login(resident)
        self.client.post(
            reverse("documents:create"),
            {
                "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                "purpose": "Employment clearance requirement",
                "copies": 1,
            },
        )
        doc_req = DocumentRequest.objects.get(user=resident)
        self.client.post(
            reverse("concerns:create"),
            {
                "category": ConcernReport.Category.WASTE,
                "location_tag": "Purok 5 Collection Area",
                "description": "Uncollected garbage bags piled up along the sidewalk since Tuesday.",
                "photo": make_uploaded_photo("waste.png"),
            },
        )
        concern = ConcernReport.objects.get(user=resident)

        # 3. Staff updates both + publishes an announcement
        self.client.force_login(staff)
        self.client.post(
            reverse("documents:review", args=[doc_req.pk]),
            {"status": DocumentRequest.Status.APPROVED, "staff_remarks": "Ready for release."},
        )
        self.client.post(
            reverse("concerns:review", args=[concern.pk]),
            {"status": ConcernReport.Status.RESOLVED, "staff_remarks": "Garbage cleared by truck."},
        )
        self.client.post(
            reverse("announcements:create"),
            {
                "title": "Weekly Cleanup Drive Notice",
                "category": Announcement.Category.EVENT,
                "content": "Join our Saturday morning barangay cleanup starting at 7:00 AM.",
            },
        )

        # Verify all 4 modules appear in the logbook
        modules_logged = set(ActivityLog.objects.values_list("module", flat=True))
        self.assertEqual(
            modules_logged,
            {
                ActivityLog.Module.ACCOUNTS,
                ActivityLog.Module.DOCUMENTS,
                ActivityLog.Module.CONCERNS,
                ActivityLog.Module.ANNOUNCEMENTS,
            },
        )

        # Verify staff logbook UI filtering, search, malformed date resilience, and actor snapshot preservation
        list_res = self.client.get(reverse("records:list"))
        self.assertContains(list_res, doc_req.reference_code)
        self.assertContains(list_res, concern.reference_code)
        self.assertContains(list_res, "Weekly Cleanup Drive Notice")

        filtered = self.client.get(
            reverse("records:list"),
            {"module": ActivityLog.Module.CONCERNS, "action": ActivityLog.Action.STATUS_CHANGED},
        )
        self.assertContains(filtered, concern.reference_code)
        self.assertNotContains(filtered, doc_req.reference_code)

        # Malformed dates & swapped date ranges never crash
        for params in (
            {"date_from": "not-a-date", "date_to": "2026-99-99"},
            {"date_from": "2026-12-31", "date_to": "2026-01-01"},
        ):
            self.assertEqual(self.client.get(reverse("records:list"), params).status_code, 200)

        # Deleting actor preserves historical actor_name via SET_NULL
        resident.delete()
        preserved = ActivityLog.objects.filter(target_reference="elena.reyes").first()
        self.assertIsNone(preserved.actor)
        self.assertEqual(preserved.actor_name, "Elena Reyes")

    def test_csv_export_neutralizes_formula_injection_and_escapes_xss_in_html(self):
        staff = self.make_user("staff", staff=True)
        record_activity(
            staff,
            module=ActivityLog.Module.DOCUMENTS,
            action=ActivityLog.Action.CREATED,
            target_reference="=CMD|' /C calc'!A0",
            summary='<script>alert("log")</script> +SUM(A1:A5)',
            previous_state="@evil",
            new_state="-1+1",
        )

        self.client.force_login(staff)
        # HTML escapes XSS
        html_res = self.client.get(reverse("records:list"))
        self.assertNotContains(html_res, '<script>alert("log")</script>')
        self.assertContains(html_res, "&lt;script&gt;alert(&quot;log&quot;)&lt;/script&gt;")

        # CSV prefixes formula triggers with single quote
        csv_res = self.client.get(reverse("records:export_csv"))
        self.assertEqual(csv_res.status_code, 200)
        self.assertEqual(csv_res["X-Content-Type-Options"], "nosniff")
        self.assertIn("text/csv", csv_res["Content-Type"])
        rows = list(csv.reader(StringIO(csv_res.content.decode("utf-8"))))
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1][3].startswith("'="))
        self.assertTrue(rows[1][6].startswith("'@"))
        self.assertTrue(rows[1][7].startswith("'-"))

    def test_database_constraints_and_query_optimization(self):
        staff = self.make_user("staff", staff=True)
        for bad in (
            {"module": "InvalidModule", "action": ActivityLog.Action.CREATED, "target_reference": "X", "summary": "Y"},
            {"module": ActivityLog.Module.ACCOUNTS, "action": "BadAction", "target_reference": "X", "summary": "Y"},
            {"module": ActivityLog.Module.ACCOUNTS, "action": ActivityLog.Action.CREATED, "target_reference": "", "summary": "Y"},
            {"module": ActivityLog.Module.ACCOUNTS, "action": ActivityLog.Action.CREATED, "target_reference": "X", "summary": ""},
        ):
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    ActivityLog.objects.create(actor=staff, **bad)

        for idx in range(30):
            record_activity(
                staff,
                module=ActivityLog.Module.DOCUMENTS,
                action=ActivityLog.Action.STATUS_CHANGED,
                target_reference=f"REQ-2026-{idx:04d}",
                summary=f"Processed request #{idx}",
            )

        self.client.force_login(staff)
        with CaptureQueriesContext(connection) as log_queries:
            page1 = self.client.get(reverse("records:list"))
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(len(page1.context["logs"]), 25)
        self.assertLessEqual(len(log_queries), 7)

        page2 = self.client.get(reverse("records:list"), {"page": 2})
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.context["logs"]), 5)
