import os
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import expect, sync_playwright


class AccountsBrowserTests(StaticLiveServerTestCase):
    browser = None
    playwright = None

    def capture(self, page, name):
        directory = os.getenv("UI_SCREENSHOT_DIR")
        if directory:
            Path(directory).mkdir(parents=True, exist_ok=True)
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(Path(directory) / f"{name}.png"), full_page=True)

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
        # Close Playwright's sync event loop before Django flushes the test database.
        if self.playwright is not None:
            try:
                self.browser.close()
            finally:
                self.playwright.stop()
        super().tearDown()

    def test_login_page_desktop_and_accessibility(self):
        page = self.open_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(self.live_server_url + "/login/")
        expect(page.locator("html")).to_have_attribute("data-interactions-ready", "true")
        expect(page.get_by_role("heading", name="Sign in to your account")).to_be_visible()
        expect(page.get_by_role("heading", name="Barangay services, ready when you need them.")).to_be_visible()
        expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
        icon_offsets = page.evaluate("""() => [...document.querySelectorAll('.auth-guide-icon')].map(box => {
            const b = box.getBoundingClientRect();
            const s = box.querySelector('svg').getBoundingClientRect();
            return {
                dx: Math.abs((b.left + b.width / 2) - (s.left + s.width / 2)),
                dy: Math.abs((b.top + b.height / 2) - (s.top + s.height / 2)),
            };
        })""")
        self.assertEqual(len(icon_offsets), 3)
        for offset in icon_offsets:
            self.assertLessEqual(offset["dx"], 1.0)
            self.assertLessEqual(offset["dy"], 1.0)
        self.capture(page, "login-desktop")
        self.assertEqual(errors, [])

    def test_narrow_layout_and_no_javascript_register(self):
        for width, motion, javascript in (
            (390, "no-preference", True),
            (768, "reduce", True),
            (1024, "no-preference", False),
        ):
            with self.subTest(width=width, motion=motion, javascript=javascript):
                page = self.open_page(
                    viewport={"width": width, "height": 850},
                    reduced_motion=motion,
                    java_script_enabled=javascript,
                )
                page.goto(self.live_server_url + "/register/")
                expect(page.get_by_role("heading", name="Create a resident account")).to_be_visible()
                expect(page.get_by_role("button", name="Create account")).to_be_enabled()
                self.assertFalse(
                    page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                )
                self.capture(page, f"register-{width}-{motion}-{javascript}")

    def test_landing_page_desktop_mobile_and_quick_request(self):
        page = self.open_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(self.live_server_url + "/")
        showcase = page.locator("[data-showcase]")
        expect(showcase).to_have_attribute("data-showcase-ready", "true")
        expect(showcase).to_have_attribute("data-showcase-settled", "true")
        expect(page.get_by_role("heading", name="Your barangay, services made simple.")).to_be_visible()
        expect(page.get_by_role("heading", name="Start a document request")).to_be_visible()
        expect(page.get_by_role("heading", name="Available barangay certificates")).to_be_visible()
        self.assertEqual(page.get_by_text("Interface showcase").count(), 0)
        self.capture(page, "landing-desktop")

        for width, height in ((375, 812), (768, 1024), (1024, 768)):
            page.set_viewport_size({"width": width, "height": height})
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
        self.capture(page, "landing-tablet")
        self.assertEqual(errors, [])

    def test_landing_page_reduced_motion_and_no_javascript(self):
        for javascript, motion in ((True, "reduce"), (False, "no-preference")):
            with self.subTest(javascript=javascript, motion=motion):
                page = self.open_page(
                    viewport={"width": 375, "height": 812},
                    java_script_enabled=javascript,
                    reduced_motion=motion,
                )
                page.goto(self.live_server_url + "/portfolio-showcase/")
                expect(page.get_by_role("heading", name="Your barangay, services made simple.")).to_be_visible()
                expect(page.get_by_role("button", name="Continue to request")).to_be_enabled()
                self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
                self.capture(page, f"landing-mobile-{javascript}")

    def test_resident_dashboard_and_profile_navigation(self):
        get_user_model().objects.create_user(
            username="maria", email="maria@example.com", full_name="Maria Santos",
            contact_number="09123456789", password="Browser-test-password!",
        )
        page = self.open_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(self.live_server_url + "/login/")
        page.get_by_label("Email or username").fill("maria")
        page.get_by_label("Password").fill("Browser-test-password!")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page).to_have_url(self.live_server_url + "/dashboard/resident/")
        expect(page.get_by_role("heading", name="Welcome, Maria Santos")).to_be_visible()
        page.get_by_text("09123456789", exact=True).scroll_into_view_if_needed()
        expect(page.get_by_text("09123456789", exact=True)).to_be_visible()
        self.capture(page, "resident-desktop")
        for width, height in ((390, 844), (375, 812), (768, 1024), (1024, 768), (844, 390)):
            page.set_viewport_size({"width": width, "height": height})
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
            expect(page.get_by_role("navigation", name="Main navigation")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        self.capture(page, "resident-mobile")
        question = page.locator("summary").filter(has_text="Can I sign in with my username?")
        question.focus()
        page.keyboard.press("Enter")
        expect(page.get_by_text("Yes. Use your email address or username", exact=False)).to_be_visible()
        page.get_by_role("link", name="Update details").click()
        expect(page.get_by_role("heading", name="Edit profile")).to_be_visible()
        page.get_by_role("link", name="Cancel", exact=True).click()
        expect(page.get_by_role("heading", name="Your profile")).to_be_visible()
        self.capture(page, "profile-mobile")
        page.get_by_role("link", name="Barangay Connect home").filter(visible=True).click()
        expect(page).to_have_url(self.live_server_url + "/")
        expect(page.locator("[data-showcase]")).to_be_visible()
        page.get_by_role("link", name="Open portal").filter(visible=True).first.click()
        expect(page).to_have_url(self.live_server_url + "/dashboard/resident/")
        self.assertEqual(errors, [])

    def test_password_visibility_and_failed_form_feedback(self):
        page = self.open_page(viewport={"width": 390, "height": 844})
        page.goto(self.live_server_url + "/login/")
        expect(page.locator("html")).to_have_attribute("data-interactions-ready", "true")
        password = page.get_by_label("Password")
        password.fill("Not-a-real-password")
        page.get_by_role("button", name="Show characters for this field").click()
        expect(password).to_have_attribute("type", "text")
        expect(password).to_have_value("Not-a-real-password")
        page.get_by_role("button", name="Hide characters for this field").click()
        expect(password).to_have_attribute("type", "password")
        page.get_by_label("Email or username").fill("missing-resident")
        page.get_by_role("button", name="Sign in", exact=True).click()
        summary = page.locator("[data-error-summary]")
        expect(summary).to_be_visible()
        expect(summary).to_be_focused()
        expect(summary).to_contain_text("Enter a valid email address or username and password.")
        self.capture(page, "login-error-mobile")

    def test_dashboard_chart_matches_database_counts(self):
        model = get_user_model()
        model.objects.create_user(
            username="staff", email="staff@example.com", full_name="Barangay Staff",
            password="Browser-test-password!", is_staff=True,
        )
        for index, is_active in enumerate((True, True, False)):
            model.objects.create_user(
                username=f"resident{index}",
                email=f"resident{index}@example.com",
                full_name=f"Resident {index}",
                is_active=is_active,
            )

        page = self.open_page(reduced_motion="reduce")
        page.goto(self.live_server_url + "/login/")
        page.get_by_label("Email or username").fill("staff@example.com")
        page.get_by_label("Password").fill("Browser-test-password!")
        page.get_by_role("button", name="Sign in").click()
        expect(page).to_have_url(self.live_server_url + "/dashboard/admin/")
        chart = page.locator("[data-account-chart]")
        expect(chart).to_be_visible()
        expect(chart).to_have_attribute("data-chart-ready", "true")
        expect(chart).to_have_attribute("data-active", "2")
        expect(chart).to_have_attribute("data-inactive", "1")
        expect(page.locator(".account-counts dd")).to_have_text(["2", "1"])
        self.capture(page, "admin-desktop")

        page.goto(self.live_server_url + "/dashboard/resident/")
        expect(page.get_by_role("heading", name="Access denied")).to_be_visible()
