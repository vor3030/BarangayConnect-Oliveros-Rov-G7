import os
import re
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from PIL import Image
from playwright.sync_api import expect, sync_playwright


class CoreFeaturesBrowserTests(StaticLiveServerTestCase):
    browser = None
    playwright = None

    def open_page(self, **options):
        if self.browser is None:
            self.playwright = sync_playwright().start()
            try:
                self.browser = self.playwright.chromium.launch(
                    channel=os.getenv("PLAYWRIGHT_CHANNEL") or None,
                    args=["--enable-unsafe-swiftshader"],
                )
            except Exception:
                self.playwright.stop()
                self.playwright = None
                raise
        return self.browser.new_page(**options)

    def tearDown(self):
        if self.playwright is not None:
            try:
                self.browser.close()
            finally:
                self.playwright.stop()
        super().tearDown()

    def assert_no_mobile_overflow(self, page, label):
        page.set_viewport_size({"width": 390, "height": 844})
        overflow = page.evaluate(
            """() => {
                const diff = document.documentElement.scrollWidth - window.innerWidth;
                if (diff <= 0) return null;
                return { diff };
            }"""
        )
        self.assertIsNone(overflow, f"Mobile horizontal overflow on {label}: {overflow}")
        page.set_viewport_size({"width": 1366, "height": 900})

    def test_concerns_announcements_notifications_records_and_analytics_end_to_end(self):
        User = get_user_model()
        User.objects.create_user(
            username="resident_core",
            email="resident.core@example.com",
            full_name="Liza Mendoza",
            contact_number="09175551234",
            password="Browser-test-password!",
        )
        User.objects.create_user(
            username="staff_core",
            email="staff.core@example.com",
            full_name="Barangay Captain",
            contact_number="09185559876",
            password="Browser-test-password!",
            is_staff=True,
        )

        page = self.open_page(viewport={"width": 1366, "height": 900}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        # 1. Resident logs in and files a Community Concern Report with a photo
        page.goto(self.live_server_url + "/login/")
        page.get_by_label("Email or username").fill("resident.core@example.com")
        page.get_by_label("Password").fill("Browser-test-password!")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page).to_have_url(self.live_server_url + "/dashboard/resident/")

        page.get_by_role("link", name="Report a concern").first.click()
        expect(page).to_have_url(self.live_server_url + "/concerns/new/")

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            photo_path = Path(tmp.name)
            Image.new("RGB", (320, 200), color=(128, 0, 0)).save(tmp, format="PNG")

        try:
            page.get_by_label("Concern category").select_option("Streetlight & Electricity")
            page.get_by_label("Location tag").fill("Purok 2 Corner Mabini Street")
            page.get_by_label("Issue description").fill(
                "Streetlight post is completely out making the corner unsafe for evening commuters."
            )
            page.locator("input[type='file']").set_input_files(str(photo_path))
            page.get_by_role("button", name="Submit report").click()
        finally:
            photo_path.unlink(missing_ok=True)

        expect(page).to_have_url(re.compile(r"/concerns/\d+/$"))
        concern_ref = page.locator(".doc-ref").first.inner_text()
        expect(page.get_by_text("Purok 2 Corner Mabini Street").first).to_be_visible()
        img_width = page.locator(".concern-photo-frame img").evaluate(
            "el => el.complete ? el.naturalWidth : 0"
        )
        self.assertGreater(img_width, 0)
        self.assert_no_mobile_overflow(page, "concern-detail")

        # Sign out resident
        page.locator(".sidebar-logout button").click()
        expect(page).to_have_url(self.live_server_url + "/login/")

        # 2. Staff logs in, publishes System Announcement, resolves Concern, checks Records & Analytics
        page.get_by_label("Email or username").fill("staff.core@example.com")
        page.get_by_label("Password").fill("Browser-test-password!")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page).to_have_url(self.live_server_url + "/dashboard/admin/")

        # Post announcement
        page.goto(self.live_server_url + "/announcements/new/")
        page.get_by_label("Announcement headline").fill("Scheduled Power Maintenance Advisory")
        page.get_by_label("Category").select_option("Schedule & Office Hours")
        page.get_by_label("Pin to top of announcements feed").check()
        page.get_by_label("Announcement details").fill(
            "Power maintenance along Purok 2 will occur this Friday from 9:00 AM to 12:00 PM."
        )
        page.get_by_role("button", name="Publish announcement").click()
        expect(page).to_have_url(re.compile(r"/announcements/\d+/$"))
        expect(page.get_by_role("heading", name="Scheduled Power Maintenance Advisory")).to_be_visible()
        self.assert_no_mobile_overflow(page, "announcement-detail")

        # Review concern: Pending -> Resolved
        page.goto(self.live_server_url + "/concerns/manage/")
        page.locator("tbody tr", has_text=concern_ref).get_by_role("link", name="Review").click()
        expect(page).to_have_url(re.compile(r"/concerns/\d+/review/$"))
        page.get_by_label("New status").select_option("Resolved")
        page.get_by_label("Staff remarks").fill("Replaced faulty streetlight bulb and verified wiring.")
        page.get_by_role("button", name="Update status").click()
        expect(page.get_by_text("status updated to Resolved")).to_be_visible()

        # Records & History Logbook
        page.goto(self.live_server_url + "/records/")
        expect(page.get_by_role("heading", name="Records & history logbook")).to_be_visible()
        expect(page.get_by_text(concern_ref).first).to_be_visible()
        expect(page.get_by_text("Scheduled Power Maintenance Advisory").first).to_be_visible()
        self.assert_no_mobile_overflow(page, "records-logbook")

        # Reporting & Analytics Dashboard with Chart.js
        page.goto(self.live_server_url + "/analytics/")
        expect(page.get_by_role("heading", name="Reporting & analytics dashboard")).to_be_visible()
        dashboard_root = page.locator("[data-analytics-dashboard]")
        expect(dashboard_root).to_have_attribute("data-analytics-charts-ready", "true")
        self.assertEqual(page.locator("[data-analytics-dashboard] canvas").count(), 4)
        self.assert_no_mobile_overflow(page, "analytics-dashboard")

        # Sign out staff
        page.locator(".sidebar-logout button").click()
        expect(page).to_have_url(self.live_server_url + "/login/")

        # 3. Resident logs back in, checks notifications, marks all read, and verifies BR-06/Records 403
        page.get_by_label("Email or username").fill("resident.core@example.com")
        page.get_by_label("Password").fill("Browser-test-password!")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.locator(".header-bell-count")).to_have_text("2")

        page.goto(self.live_server_url + "/announcements/notifications/")
        expect(page.get_by_text("Scheduled Power Maintenance Advisory", exact=False).first).to_be_visible()
        expect(page.get_by_text(f"{concern_ref} is now Resolved")).to_be_visible()
        self.assert_no_mobile_overflow(page, "notifications-inbox")

        page.get_by_role("button", name=re.compile(r"Mark all read")).click()
        expect(page.get_by_text("Marked 2 notifications as read.")).to_be_visible()

        # Resident strictly blocked from Analytics (BR-06) & Records
        page.goto(self.live_server_url + "/analytics/")
        expect(page.get_by_role("heading", name="Access denied")).to_be_visible()
        page.goto(self.live_server_url + "/records/")
        expect(page.get_by_role("heading", name="Access denied")).to_be_visible()

        self.assertEqual(errors, [])
