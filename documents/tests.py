from unittest.mock import patch

from django.db import IntegrityError, connection, transaction
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.views.defaults import server_error

from accounts.models import User

from .models import DocumentRequest, DocumentRequestLog


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ResidentDocumentRequestTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
        )

    def make_request(self, user, **overrides):
        defaults = {
            "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            "purpose": "Local employment application",
            "copies": 1,
            "notes": "Purok 2 pickup",
            "status": DocumentRequest.Status.PENDING,
        }
        return DocumentRequest.objects.create(user=user, **(defaults | overrides))

    def test_anonymous_users_are_redirected_to_login(self):
        resident = self.make_user("maria")
        doc_request = self.make_request(resident)
        for url in (
            reverse("documents:list"),
            reverse("documents:create"),
            reverse("documents:detail", args=[doc_request.pk]),
            reverse("documents:update", args=[doc_request.pk]),
            reverse("documents:delete", args=[doc_request.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_resident_can_create_document_request_defaulting_to_pending(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)

        response = self.client.post(
            reverse("documents:create"),
            {
                "document_type": DocumentRequest.DocumentType.INDIGENCY,
                "purpose": "Hospital medical assistance",
                "copies": 2,
                "notes": "Will claim on weekday morning.",
                "status": DocumentRequest.Status.APPROVED,
            },
            follow=True,
        )
        created = DocumentRequest.objects.get(user=resident)
        self.assertRedirects(response, reverse("documents:detail", args=[created.pk]))
        self.assertEqual(created.status, DocumentRequest.Status.PENDING)
        self.assertEqual(created.copies, 2)
        self.assertContains(response, created.reference_code)
        self.assertContains(response, "Pending review")
        self.assertEqual(DocumentRequestLog.objects.filter(request=created).count(), 1)

    def test_create_validation_enforces_required_fields_and_business_rules(self):
        resident = self.make_user("maria")
        self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            status=DocumentRequest.Status.PENDING,
        )
        self.client.force_login(resident)

        response = self.client.post(
            reverse("documents:create"),
            {
                "document_type": "",
                "purpose": "abc",
                "copies": 9,
                "notes": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("document_type", response.context["form"].errors)
        self.assertIn("purpose", response.context["form"].errors)
        self.assertIn("copies", response.context["form"].errors)

        duplicate = self.client.post(
            reverse("documents:create"),
            {
                "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                "purpose": "Second job application",
                "copies": 1,
                "notes": "",
            },
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertFormError(
            duplicate.context["form"],
            "document_type",
            "You already have a pending request for Barangay Clearance. "
            "Edit your existing request or wait for barangay staff to process it.",
        )
        self.assertEqual(DocumentRequest.objects.filter(user=resident).count(), 1)

    def test_resident_can_resubmit_same_type_after_previous_is_completed(self):
        resident = self.make_user("maria")
        self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.RESIDENCY,
            status=DocumentRequest.Status.COMPLETED,
        )
        self.client.force_login(resident)

        response = self.client.post(
            reverse("documents:create"),
            {
                "document_type": DocumentRequest.DocumentType.RESIDENCY,
                "purpose": "School scholarship renewal",
                "copies": 1,
                "notes": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            DocumentRequest.objects.filter(
                user=resident,
                document_type=DocumentRequest.DocumentType.RESIDENCY,
            ).count(),
            2,
        )

    def test_resident_only_sees_and_modifies_own_requests(self):
        maria = self.make_user("maria")
        jose = self.make_user("jose")
        maria_req = self.make_request(maria, purpose="Maria job clearance")
        jose_req = self.make_request(jose, purpose="Jose bank application")

        self.client.force_login(maria)
        list_response = self.client.get(reverse("documents:list"))
        self.assertContains(list_response, "Maria job clearance")
        self.assertNotContains(list_response, "Jose bank application")

        self.assertEqual(
            self.client.get(reverse("documents:detail", args=[jose_req.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("documents:update", args=[jose_req.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("documents:delete", args=[jose_req.pk])).status_code,
            403,
        )
        self.assertTrue(DocumentRequest.objects.filter(pk=jose_req.pk).exists())
        self.assertEqual(
            self.client.get(reverse("documents:detail", args=[maria_req.pk])).status_code,
            200,
        )

    def test_resident_can_update_and_delete_pending_request_but_not_processed_one(self):
        resident = self.make_user("maria")
        pending_req = self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            purpose="Initial purpose text",
        )
        approved_req = self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.RESIDENCY,
            purpose="Approved residency purpose",
            status=DocumentRequest.Status.APPROVED,
        )
        self.client.force_login(resident)

        update_response = self.client.post(
            reverse("documents:update", args=[pending_req.pk]),
            {
                "document_type": DocumentRequest.DocumentType.INDIGENCY,
                "purpose": "Updated scholarship requirement",
                "copies": 3,
                "notes": "Updated purok note",
            },
            follow=True,
        )
        self.assertRedirects(update_response, reverse("documents:detail", args=[pending_req.pk]))
        pending_req.refresh_from_db()
        self.assertEqual(pending_req.document_type, DocumentRequest.DocumentType.INDIGENCY)
        self.assertEqual(pending_req.purpose, "Updated scholarship requirement")
        self.assertEqual(pending_req.copies, 3)
        self.assertEqual(pending_req.status, DocumentRequest.Status.PENDING)
        self.assertEqual(pending_req.status_logs.count(), 1)

        blocked_edit = self.client.post(
            reverse("documents:update", args=[approved_req.pk]),
            {
                "document_type": DocumentRequest.DocumentType.RESIDENCY,
                "purpose": "Attempted edit after approval",
                "copies": 2,
                "notes": "",
            },
            follow=True,
        )
        self.assertRedirects(blocked_edit, reverse("documents:detail", args=[approved_req.pk]))
        self.assertContains(blocked_edit, "can no longer be edited")
        approved_req.refresh_from_db()
        self.assertEqual(approved_req.purpose, "Approved residency purpose")

        blocked_delete = self.client.post(
            reverse("documents:delete", args=[approved_req.pk]),
            follow=True,
        )
        self.assertRedirects(blocked_delete, reverse("documents:detail", args=[approved_req.pk]))
        self.assertContains(blocked_delete, "cannot be cancelled")
        self.assertTrue(DocumentRequest.objects.filter(pk=approved_req.pk).exists())

        delete_confirm = self.client.get(reverse("documents:delete", args=[pending_req.pk]))
        self.assertContains(delete_confirm, "Cancel this document request?")
        delete_response = self.client.post(
            reverse("documents:delete", args=[pending_req.pk]),
            follow=True,
        )
        self.assertRedirects(delete_response, reverse("documents:list"))
        self.assertContains(delete_response, "was cancelled and removed")
        self.assertFalse(DocumentRequest.objects.filter(pk=pending_req.pk).exists())

    def test_list_filtering_search_and_resident_dashboard_counts(self):
        resident = self.make_user("maria")
        self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            purpose="Passport renewal ID",
            status=DocumentRequest.Status.PENDING,
        )
        self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.RESIDENCY,
            purpose="School enrollment proof",
            status=DocumentRequest.Status.COMPLETED,
        )
        self.client.force_login(resident)

        filtered = self.client.get(reverse("documents:list"), {"status": "Completed"})
        self.assertContains(filtered, "School enrollment proof")
        self.assertNotContains(filtered, "Passport renewal ID")

        searched = self.client.get(reverse("documents:list"), {"q": "Passport"})
        self.assertContains(searched, "Passport renewal ID")
        self.assertNotContains(searched, "School enrollment proof")

        dash = self.client.get(reverse("resident_dashboard"))
        self.assertEqual(dash.context["request_counts"]["total_requests"], 2)
        self.assertEqual(dash.context["request_counts"]["pending_requests"], 1)
        self.assertContains(dash, "Recent document requests")

    def test_staff_cannot_submit_edit_or_cancel_resident_requests_via_resident_views(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident)
        self.client.force_login(staff)

        self.assertEqual(self.client.get(reverse("documents:create")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("documents:update", args=[doc_request.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("documents:delete", args=[doc_request.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("documents:detail", args=[doc_request.pk])).status_code,
            200,
        )


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminDocumentRequestTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
        )

    def make_request(self, user, **overrides):
        defaults = {
            "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            "purpose": "Local employment requirement",
            "copies": 1,
            "notes": "Purok 3",
            "status": DocumentRequest.Status.PENDING,
        }
        return DocumentRequest.objects.create(user=user, **(defaults | overrides))

    def test_residents_are_blocked_from_admin_management_routes(self):
        resident = self.make_user("maria")
        doc_request = self.make_request(resident, status=DocumentRequest.Status.REJECTED)
        self.client.force_login(resident)

        self.assertEqual(self.client.get(reverse("documents:manage_list")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("documents:review", args=[doc_request.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("documents:review", args=[doc_request.pk]),
                {"status": DocumentRequest.Status.APPROVED, "staff_remarks": "Trying to self-approve"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("documents:admin_delete", args=[doc_request.pk])).status_code,
            403,
        )

    def test_staff_queue_lists_all_residents_and_supports_filters(self):
        maria = self.make_user("maria")
        jose = self.make_user("jose")
        staff = self.make_user("staff", staff=True)

        req1 = self.make_request(
            maria,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            purpose="Maria employment clearance",
            status=DocumentRequest.Status.PENDING,
        )
        req2 = self.make_request(
            jose,
            document_type=DocumentRequest.DocumentType.INDIGENCY,
            purpose="Jose medical assistance",
            status=DocumentRequest.Status.APPROVED,
        )

        self.client.force_login(staff)
        self.assertRedirects(
            self.client.get(reverse("documents:list")),
            reverse("documents:manage_list"),
        )

        all_res = self.client.get(reverse("documents:manage_list"))
        self.assertContains(all_res, req1.reference_code)
        self.assertContains(all_res, req2.reference_code)

        by_status = self.client.get(reverse("documents:manage_list"), {"status": "Pending"})
        self.assertContains(by_status, "Maria employment clearance")
        self.assertNotContains(by_status, "Jose medical assistance")

        by_type = self.client.get(
            reverse("documents:manage_list"),
            {"document_type": DocumentRequest.DocumentType.INDIGENCY},
        )
        self.assertContains(by_type, "Jose medical assistance")
        self.assertNotContains(by_type, "Maria employment clearance")

        by_search = self.client.get(reverse("documents:manage_list"), {"q": "jose@example.com"})
        self.assertContains(by_search, "Jose medical assistance")
        self.assertNotContains(by_search, "Maria employment clearance")

    def test_staff_status_transitions_and_audit_logging(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident)
        self.client.force_login(staff)

        approve_res = self.client.post(
            reverse("documents:review", args=[doc_request.pk]),
            {
                "status": DocumentRequest.Status.APPROVED,
                "staff_remarks": "Ready for pickup at Window 2.",
            },
            follow=True,
        )
        self.assertRedirects(approve_res, reverse("documents:review", args=[doc_request.pk]))
        self.assertContains(approve_res, "status updated to Approved")
        doc_request.refresh_from_db()
        self.assertEqual(doc_request.status, DocumentRequest.Status.APPROVED)
        self.assertEqual(doc_request.reviewed_by, staff)
        self.assertIsNotNone(doc_request.processed_at)
        self.assertEqual(doc_request.staff_remarks, "Ready for pickup at Window 2.")

        complete_res = self.client.post(
            reverse("documents:review", args=[doc_request.pk]),
            {
                "status": DocumentRequest.Status.COMPLETED,
                "staff_remarks": "Claimed with valid government ID.",
            },
            follow=True,
        )
        self.assertRedirects(complete_res, reverse("documents:review", args=[doc_request.pk]))
        doc_request.refresh_from_db()
        self.assertEqual(doc_request.status, DocumentRequest.Status.COMPLETED)
        self.assertEqual(doc_request.status_logs.count(), 2)

        revert_res = self.client.post(
            reverse("documents:review", args=[doc_request.pk]),
            {
                "status": DocumentRequest.Status.PENDING,
                "staff_remarks": "Try reverting",
            },
            follow=True,
        )
        self.assertContains(revert_res, "cannot be transitioned further")
        doc_request.refresh_from_db()
        self.assertEqual(doc_request.status, DocumentRequest.Status.COMPLETED)

    def test_rejection_requires_staff_remarks_and_allows_admin_removal(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident)
        self.client.force_login(staff)

        missing_remarks = self.client.post(
            reverse("documents:review", args=[doc_request.pk]),
            {"status": DocumentRequest.Status.REJECTED, "staff_remarks": "no"},
        )
        self.assertEqual(missing_remarks.status_code, 200)
        self.assertFormError(
            missing_remarks.context["form"],
            "staff_remarks",
            "Provide a clear reason (at least 5 characters) when rejecting a document request.",
        )

        # Cannot remove while still Pending
        blocked_remove = self.client.post(
            reverse("documents:admin_delete", args=[doc_request.pk]),
            follow=True,
        )
        self.assertContains(blocked_remove, "Only Rejected requests can be removed")
        self.assertTrue(DocumentRequest.objects.filter(pk=doc_request.pk).exists())

        # Reject with valid reason
        self.client.post(
            reverse("documents:review", args=[doc_request.pk]),
            {
                "status": DocumentRequest.Status.REJECTED,
                "staff_remarks": "Address outside pilot barangay coverage.",
            },
        )
        doc_request.refresh_from_db()
        self.assertEqual(doc_request.status, DocumentRequest.Status.REJECTED)

        # Staff can now delete Rejected record
        confirm_page = self.client.get(reverse("documents:admin_delete", args=[doc_request.pk]))
        self.assertContains(confirm_page, "Remove rejected request?")
        deleted = self.client.post(
            reverse("documents:admin_delete", args=[doc_request.pk]),
            follow=True,
        )
        self.assertRedirects(deleted, reverse("documents:manage_list"))
        self.assertContains(deleted, "was permanently removed")
        self.assertFalse(DocumentRequest.objects.filter(pk=doc_request.pk).exists())

    def test_admin_dashboard_shows_pending_queue_and_counts(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        pending = self.make_request(resident, purpose="Pending clearance review")
        self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.RESIDENCY,
            status=DocumentRequest.Status.COMPLETED,
        )

        self.client.force_login(staff)
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.context["request_counts"]["pending_requests"], 1)
        self.assertEqual(response.context["request_counts"]["total_requests"], 2)
        self.assertContains(response, pending.reference_code)
        self.assertContains(response, "Pending clearance review")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DocumentRequestHardeningTests(TestCase):
    password = "Test-password-barangay-1!"

    def make_user(self, username, staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=f"{username.title()} User",
            password=self.password,
            is_staff=staff,
        )

    def make_request(self, user, **overrides):
        defaults = {
            "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            "purpose": "Local employment application",
            "copies": 1,
            "notes": "Purok 2 pickup",
            "status": DocumentRequest.Status.PENDING,
        }
        return DocumentRequest.objects.create(user=user, **(defaults | overrides))

    def test_all_core_routes_including_admin_routes_require_login(self):
        resident = self.make_user("maria")
        doc_request = self.make_request(resident)
        protected_urls = (
            reverse("documents:list"),
            reverse("documents:create"),
            reverse("documents:detail", args=[doc_request.pk]),
            reverse("documents:update", args=[doc_request.pk]),
            reverse("documents:delete", args=[doc_request.pk]),
            reverse("documents:manage_list"),
            reverse("documents:review", args=[doc_request.pk]),
            reverse("documents:admin_delete", args=[doc_request.pk]),
        )
        for url in protected_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_server_side_validation_rejects_punctuation_only_purpose_and_invalid_copies(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)

        bad_payloads = [
            {
                "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                "purpose": ".....",
                "copies": 1,
                "notes": "",
                "expected_field": "purpose",
            },
            {
                "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                "purpose": "Valid employment clearance",
                "copies": 0,
                "notes": "",
                "expected_field": "copies",
            },
            {
                "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                "purpose": "Valid employment clearance",
                "copies": -2,
                "notes": "",
                "expected_field": "copies",
            },
            {
                "document_type": "Nonexistent Certificate",
                "purpose": "Valid employment clearance",
                "copies": 1,
                "notes": "",
                "expected_field": "document_type",
            },
            {
                "document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                "purpose": "Valid employment clearance",
                "copies": 1,
                "notes": "x" * 1005,
                "expected_field": "notes",
            },
        ]
        for payload in bad_payloads:
            expected_field = payload.pop("expected_field")
            with self.subTest(expected_field=expected_field, payload=payload):
                response = self.client.post(reverse("documents:create"), payload)
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected_field, response.context["form"].errors)
                self.assertContains(response, "Please fix the highlighted errors")
        self.assertEqual(DocumentRequest.objects.count(), 0)

    def test_rejection_remarks_rejects_punctuation_only_and_whitespace(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident)
        self.client.force_login(staff)

        for bad_remarks in ("     ", ".....", "a ! ?"):
            with self.subTest(remarks=bad_remarks):
                response = self.client.post(
                    reverse("documents:review", args=[doc_request.pk]),
                    {
                        "status": DocumentRequest.Status.REJECTED,
                        "staff_remarks": bad_remarks,
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("staff_remarks", response.context["form"].errors)
                self.assertContains(response, "Please fix the highlighted errors")
        doc_request.refresh_from_db()
        self.assertEqual(doc_request.status, DocumentRequest.Status.PENDING)

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "localhost"])
    def test_invalid_urls_and_nonexistent_ids_render_custom_404_without_debug_trace(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)

        self.client.force_login(resident)
        for url in (
            "/this-page-does-not-exist/",
            reverse("documents:detail", args=[999999]),
            reverse("documents:update", args=[999999]),
            reverse("documents:delete", args=[999999]),
            "/requests/not-a-number/",
        ):
            with self.subTest(role="resident", url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertContains(response, "Page not found", status_code=404)
                self.assertContains(response, "Error 404", status_code=404)
                self.assertNotContains(response, "Traceback", status_code=404)
                self.assertNotContains(response, "Page not found at", status_code=404)

        self.client.force_login(staff)
        for url in (
            reverse("documents:review", args=[999999]),
            reverse("documents:admin_delete", args=[999999]),
        ):
            with self.subTest(role="staff", url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertContains(response, "Page not found", status_code=404)

    def test_custom_500_template_renders_standalone_without_request_context(self):
        rendered = render_to_string("500.html", {})
        self.assertIn("Something went wrong on our side", rendered)
        self.assertIn("Error 500", rendered)
        self.assertNotIn("Traceback", rendered)

        request = RequestFactory().get("/boom/")
        response = server_error(request)
        self.assertEqual(response.status_code, 500)
        self.assertIn(b"Something went wrong on our side", response.content)

    def test_oversized_numeric_search_query_does_not_crash_and_valid_ref_matches(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident, purpose="Passport verification clearance")

        huge_queries = (
            "999999999999999999999999999999",
            "REQ-2026-99999999999999999999999",
            "REQ-invalid",
        )
        self.client.force_login(resident)
        for query in huge_queries:
            with self.subTest(role="resident", q=query):
                res = self.client.get(reverse("documents:list"), {"q": query})
                self.assertEqual(res.status_code, 200)
        matched = self.client.get(reverse("documents:list"), {"q": doc_request.reference_code})
        self.assertContains(matched, doc_request.reference_code)

        self.client.force_login(staff)
        for query in huge_queries:
            with self.subTest(role="staff", q=query):
                res = self.client.get(reverse("documents:manage_list"), {"q": query})
                self.assertEqual(res.status_code, 200)
        staff_matched = self.client.get(
            reverse("documents:manage_list"), {"q": doc_request.reference_code}
        )
        self.assertContains(staff_matched, doc_request.reference_code)

    def test_delete_and_update_actions_never_mutate_on_get_and_reject_unsupported_methods(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        pending_req = self.make_request(resident, purpose="Original purpose value")
        rejected_req = self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.RESIDENCY,
            status=DocumentRequest.Status.REJECTED,
            staff_remarks="Incomplete residency details.",
        )

        self.client.force_login(resident)
        self.assertEqual(
            self.client.get(
                reverse("documents:update", args=[pending_req.pk]),
                {"purpose": "Mutated via GET"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("documents:delete", args=[pending_req.pk])).status_code,
            200,
        )
        pending_req.refresh_from_db()
        self.assertEqual(pending_req.purpose, "Original purpose value")
        self.assertEqual(self.client.post(reverse("documents:list")).status_code, 405)
        self.assertEqual(
            self.client.post(reverse("documents:detail", args=[pending_req.pk])).status_code,
            405,
        )
        self.assertEqual(
            self.client.delete(reverse("documents:delete", args=[pending_req.pk])).status_code,
            405,
        )

        self.client.force_login(staff)
        self.assertEqual(
            self.client.get(
                reverse("documents:review", args=[pending_req.pk]),
                {"status": DocumentRequest.Status.APPROVED},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("documents:admin_delete", args=[rejected_req.pk])).status_code,
            200,
        )
        pending_req.refresh_from_db()
        self.assertEqual(pending_req.status, DocumentRequest.Status.PENDING)
        self.assertTrue(DocumentRequest.objects.filter(pk=rejected_req.pk).exists())
        self.assertEqual(self.client.post(reverse("documents:manage_list")).status_code, 405)

    def test_post_actions_enforce_csrf_protection(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident)
        rejected_req = self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.INDIGENCY,
            status=DocumentRequest.Status.REJECTED,
            staff_remarks="Missing proof of residency.",
        )

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(resident)
        self.assertContains(csrf_client.get(reverse("documents:create")), "csrfmiddlewaretoken")
        self.assertEqual(
            csrf_client.post(
                reverse("documents:create"),
                {
                    "document_type": DocumentRequest.DocumentType.RESIDENCY,
                    "purpose": "Valid residency request",
                    "copies": 1,
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            csrf_client.post(reverse("documents:delete", args=[doc_request.pk])).status_code,
            403,
        )
        self.assertTrue(DocumentRequest.objects.filter(pk=doc_request.pk).exists())

        csrf_client.force_login(staff)
        self.assertEqual(
            csrf_client.post(
                reverse("documents:review", args=[doc_request.pk]),
                {"status": DocumentRequest.Status.APPROVED, "staff_remarks": "Approved"},
            ).status_code,
            403,
        )
        self.assertEqual(
            csrf_client.post(reverse("documents:admin_delete", args=[rejected_req.pk])).status_code,
            403,
        )
        self.assertTrue(DocumentRequest.objects.filter(pk=rejected_req.pk).exists())

    def test_user_input_is_html_escaped_without_safe_filter(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        xss_payload = '<script>alert("xss")</script> employment'
        doc_request = self.make_request(
            resident,
            purpose=xss_payload,
            notes='<img src=x onerror=alert("notes")>',
            staff_remarks='<b>unsafe</b><script>alert("staff")</script>',
        )

        self.client.force_login(resident)
        for url in (reverse("documents:list"), reverse("documents:detail", args=[doc_request.pk])):
            response = self.client.get(url)
            self.assertNotContains(response, '<script>alert("xss")</script>')
            self.assertContains(response, "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;")

        self.client.force_login(staff)
        review_response = self.client.get(reverse("documents:review", args=[doc_request.pk]))
        self.assertNotContains(review_response, '<script>alert("staff")</script>')
        self.assertContains(review_response, "&lt;script&gt;alert(&quot;staff&quot;)&lt;/script&gt;")

    def test_database_constraints_and_on_delete_behaviors(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        existing = self.make_request(
            resident,
            document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
            reviewed_by=staff,
        )
        log = DocumentRequestLog.objects.create(
            request=existing,
            changed_by=staff,
            previous_status="",
            new_status=DocumentRequest.Status.PENDING,
            note="Submitted",
        )

        # Check constraints enforced directly at DB level
        for bad_kwargs in (
            {"document_type": DocumentRequest.DocumentType.RESIDENCY, "copies": 0},
            {"document_type": DocumentRequest.DocumentType.RESIDENCY, "copies": 6},
            {"document_type": DocumentRequest.DocumentType.RESIDENCY, "status": "Invalid"},
            {"document_type": "Invalid Document Type", "copies": 1},
            {"document_type": DocumentRequest.DocumentType.RESIDENCY, "purpose": ""},
            {"document_type": DocumentRequest.DocumentType.BARANGAY_CLEARANCE, "status": "Pending"},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self.make_request(resident, **bad_kwargs)

        # SET_NULL preserves request and log when reviewer account is deleted
        staff.delete()
        existing.refresh_from_db()
        log.refresh_from_db()
        self.assertIsNone(existing.reviewed_by)
        self.assertIsNone(log.changed_by)

        # CASCADE removes logs when request is deleted, and requests when resident is deleted
        existing.delete()
        self.assertFalse(DocumentRequestLog.objects.filter(pk=log.pk).exists())
        second = self.make_request(resident, document_type=DocumentRequest.DocumentType.RESIDENCY)
        resident.delete()
        self.assertFalse(DocumentRequest.objects.filter(pk=second.pk).exists())

    def test_atomic_status_update_rolls_back_on_log_failure(self):
        resident = self.make_user("maria")
        staff = self.make_user("staff", staff=True)
        doc_request = self.make_request(resident)
        self.client.force_login(staff)

        with patch(
            "documents.views.DocumentRequestLog.objects.create",
            side_effect=RuntimeError("Simulated audit log failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("documents:review", args=[doc_request.pk]),
                    {
                        "status": DocumentRequest.Status.APPROVED,
                        "staff_remarks": "Ready for pickup.",
                    },
                )

        doc_request.refresh_from_db()
        self.assertEqual(doc_request.status, DocumentRequest.Status.PENDING)
        self.assertIsNone(doc_request.reviewed_by)
        self.assertIsNone(doc_request.processed_at)

    def test_list_views_avoid_n_plus_one_queries_with_select_related(self):
        staff = self.make_user("staff", staff=True)
        residents = [self.make_user(f"resident{i}") for i in range(6)]
        for idx, res_user in enumerate(residents):
            self.make_request(
                res_user,
                document_type=DocumentRequest.DocumentType.BARANGAY_CLEARANCE,
                purpose=f"Resident {idx} employment clearance",
                reviewed_by=staff,
            )

        self.client.force_login(residents[0])
        with CaptureQueriesContext(connection) as resident_queries:
            res = self.client.get(reverse("documents:list"))
        self.assertEqual(res.status_code, 200)
        self.assertLessEqual(len(resident_queries), 6)

        self.client.force_login(staff)
        with CaptureQueriesContext(connection) as queue_queries:
            queue = self.client.get(reverse("documents:manage_list"))
        self.assertEqual(queue.status_code, 200)
        self.assertLessEqual(len(queue_queries), 6)

        with CaptureQueriesContext(connection) as dash_queries:
            dash = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertLessEqual(len(dash_queries), 7)
