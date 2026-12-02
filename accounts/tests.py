from io import BytesIO

from asgiref.sync import async_to_sync
from django.contrib.auth import SESSION_KEY, aauthenticate
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from PIL import Image

from .models import User


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountTests(TestCase):
    password = "Random-school-password-39!"

    def setUp(self):
        super().setUp()
        cache.clear()

    def make_user(self, username, staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            full_name=username.title(),
            password=self.password,
            is_staff=staff,
        )

    def register_data(self, **changes):
        data = {
            "username": "maria",
            "email": "Maria@example.com",
            "full_name": "Maria Santos",
            "password1": self.password,
            "password2": self.password,
        }
        return data | changes

    def test_registration_hashes_password_and_assigns_resident(self):
        response = self.client.post(
            reverse("register"), self.register_data(is_staff="on"), follow=True
        )
        self.assertRedirects(response, reverse("login"))
        self.assertContains(response, "Your account was created.")
        user = User.objects.get(email="maria@example.com")
        self.assertFalse(user.is_staff)
        self.assertNotEqual(user.password, self.password)
        self.assertTrue(user.check_password(self.password))

    def test_registration_rejects_invalid_and_duplicate_fields(self):
        self.make_user("maria")
        response = self.client.post(
            reverse("register"), self.register_data(username="MARIA")
        )
        self.assertFormError(response.context["form"], "email", "An account already uses this email address.")
        self.assertFormError(response.context["form"], "username", "This username is already taken.")
        response = self.client.post(
            reverse("register"),
            self.register_data(username="new-user", email="invalid-email", password2="mismatch", full_name=""),
        )
        self.assertEqual(set(response.context["form"].errors), {"email", "password2", "full_name"})
        self.assertEqual(User.objects.count(), 1)

    def test_login_routes_each_role_and_blocks_the_other_dashboard(self):
        for user, dashboard, other in [
            (self.make_user("maria"), "resident_dashboard", "admin_dashboard"),
            (self.make_user("staff", staff=True), "admin_dashboard", "resident_dashboard"),
        ]:
            with self.subTest(role=user.role_label):
                self.client.logout()
                response = self.client.post(
                    reverse("login"),
                    {
                        "username": user.email.upper(),
                        "password": self.password,
                        "next": reverse(other),
                    },
                    follow=True,
                )
                self.assertEqual(response.request["PATH_INFO"], reverse(dashboard))
                self.assertContains(response, f"{user.role_label} dashboard")
                self.assertEqual(self.client.get(reverse(other)).status_code, 403)

    def test_bad_credentials_and_logout(self):
        user = self.make_user("maria")
        response = self.client.post(
            reverse("login"), {"username": user.email, "password": "incorrect"}
        )
        self.assertContains(response, "Enter a valid email address or username and password.")
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_protected_pages_redirect_to_login(self):
        for name in ("dashboard", "resident_dashboard", "admin_dashboard", "profile", "edit_profile"):
            path = reverse(name)
            self.assertRedirects(self.client.get(path), f"{reverse('login')}?next={path}")

    def test_dashboard_profile_completion_uses_actual_details(self):
        user = self.make_user("maria")
        self.client.force_login(user)
        response = self.client.get(reverse("resident_dashboard"))
        self.assertEqual(response.context["profile_completed_fields"], 3)
        self.assertEqual(response.context["profile_completion"], 75)
        user.contact_number = "09123456789"
        user.save(update_fields=["contact_number"])
        response = self.client.get(reverse("resident_dashboard"))
        self.assertEqual(response.context["profile_completed_fields"], 4)
        self.assertEqual(response.context["profile_completion"], 100)

    def test_showcase_is_public_and_does_not_expose_account_details(self):
        self.assertEqual(reverse("home"), "/")
        self.assertEqual(reverse("dashboard"), "/dashboard/")
        home = self.client.get(reverse("home"))
        self.assertContains(home, "Your barangay,")
        self.assertContains(home, 'class="brand" href="/"')
        self.assertNotContains(home, "Interface showcase")
        self.assertNotContains(home, "Illustrative UI only")
        url = reverse("portfolio_showcase")
        response = self.client.get(url)
        self.assertContains(response, "Your barangay,")
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 405)
        user = self.make_user("private-resident")
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("home")), "data-showcase")
        response = self.client.get(url)
        self.assertContains(response, "data-showcase")
        self.assertNotContains(response, user.email)
        self.assertNotContains(response, user.full_name)
        self.assertNotContains(response, 'class="portal-sidebar"')

    def test_username_login_is_case_insensitive_for_both_roles(self):
        for username, staff, dashboard in (
            ("maria", False, "resident_dashboard"),
            ("operator", True, "admin_dashboard"),
        ):
            user = self.make_user(username, staff=staff)
            with self.subTest(role=user.role_label):
                self.client.logout()
                response = self.client.post(reverse("login"), {
                    "username": f"  {username.upper()}  ", "password": self.password,
                }, follow=True)
                self.assertEqual(response.request["PATH_INFO"], reverse(dashboard))
                self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))

    def test_async_authentication_accepts_email_and_username(self):
        user = self.make_user("maria")
        for identifier in (user.email.upper(), user.username.upper()):
            with self.subTest(identifier=identifier):
                result = async_to_sync(aauthenticate)(username=identifier, password=self.password)
                self.assertEqual(result.pk, user.pk)

    def test_login_rejects_inactive_users_and_invalid_identifiers(self):
        user = self.make_user("maria")
        for identifier in (user.email, user.username, "missing", "missing@example.com"):
            with self.subTest(identifier=identifier, reason="wrong password"):
                response = self.client.post(reverse("login"), {
                    "username": identifier, "password": "incorrect",
                })
                self.assertContains(response, "Enter a valid email address or username and password.")
                self.assertNotIn(SESSION_KEY, self.client.session)
        user.is_active = False
        user.save(update_fields=["is_active"])
        for identifier in (user.email, user.username):
            with self.subTest(identifier=identifier, reason="inactive"):
                response = self.client.post(reverse("login"), {
                    "username": identifier, "password": self.password,
                })
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(SESSION_KEY, self.client.session)

    def test_ambiguous_email_and_username_fail_without_server_error(self):
        user = self.make_user("maria")
        User.objects.create_user(
            username=user.email, email="other@example.com", full_name="Other Resident",
            password=self.password,
        )
        response = self.client.post(reverse("login"), {
            "username": user.email, "password": self.password,
        })
        self.assertContains(response, "Enter a valid email address or username and password.")
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertIsNone(async_to_sync(aauthenticate)(username=user.email, password=self.password))
        self.assertTrue(self.client.login(username=user.username, password=self.password))

    def test_admin_panel_uses_unified_login_and_strict_role_based_access(self):
        resident = self.make_user("maria", staff=False)
        staff = self.make_user("staff", staff=True)
        superuser = User.objects.create_superuser(
            username="operator", email="operator@example.com", full_name="Operator",
            password=self.password,
        )

        # Anonymous users never see /admin/login/; they redirect to unified /login/
        self.assertRedirects(self.client.get("/admin"), f"{reverse('login')}?next=/admin/")
        self.assertRedirects(self.client.get(reverse("admin:index")), f"{reverse('login')}?next=/admin/")
        self.assertRedirects(self.client.get(reverse("admin:login")), reverse("login"))

        # Residents receive 403 on all /admin/ endpoints and cannot use next=/admin/
        self.client.force_login(resident)
        for url in ("/admin", reverse("admin:index"), reverse("admin:login")):
            with self.subTest(role="resident", url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)
                self.assertContains(response, "Access denied", status_code=403)
        self.client.logout()
        res_login = self.client.post(
            reverse("login"),
            {"username": resident.username, "password": self.password, "next": "/admin/"},
            follow=True,
        )
        self.assertEqual(res_login.request["PATH_INFO"], reverse("resident_dashboard"))

        # Non-superuser staff receive 403 on /admin/ and land on /dashboard/admin/ when next=/admin/
        self.client.force_login(staff)
        for url in ("/admin", reverse("admin:index"), reverse("admin:login")):
            with self.subTest(role="staff", url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        staff_login = self.client.post(
            reverse("login"),
            {"username": staff.username, "password": self.password, "next": "/admin/"},
            follow=True,
        )
        self.assertEqual(staff_login.request["PATH_INFO"], reverse("admin_dashboard"))

        # Superuser signing in via unified /login/ with username & next=/admin/ enters /admin/
        self.client.logout()
        super_login = self.client.post(
            reverse("login"),
            {"username": superuser.username, "password": self.password, "next": reverse("admin:index")},
        )
        self.assertRedirects(super_login, reverse("admin:index"))
        self.assertEqual(self.client.session[SESSION_KEY], str(superuser.pk))
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertRedirects(self.client.get(reverse("admin:login")), reverse("admin:index"))

    def test_profile_is_private_and_updates_only_allowed_fields(self):
        resident = self.make_user("maria")
        other = self.make_user("jose")
        self.client.force_login(resident)
        response = self.client.get(reverse("profile"), {"user": other.pk})
        self.assertContains(response, resident.email)
        self.assertNotContains(response, other.email)
        url = reverse("edit_profile")
        response = self.client.post(
            url, {"full_name": "Maria Santos", "email": other.email.upper()}
        )
        self.assertFormError(response.context["form"], "email", "An account already uses this email address.")
        response = self.client.post(
            url,
            {
                "full_name": "Maria Santos",
                "email": "Updated@example.com",
                "contact_number": "09171234567",
                "user": other.pk,
                "is_staff": "on",
            },
            follow=True,
        )
        self.assertRedirects(response, reverse("profile"))
        self.assertContains(response, "Your profile was updated.")
        resident.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(resident.full_name, "Maria Santos")
        self.assertEqual(resident.email, "updated@example.com")
        self.assertEqual(resident.contact_number, "09171234567")
        self.assertFalse(resident.is_staff)
        self.assertEqual(other.full_name, "Jose")

    def test_only_superusers_can_access_account_management(self):
        staff = self.make_user("staff", staff=True)
        superuser = User.objects.create_superuser(
            username="operator",
            email="operator@example.com",
            full_name="Barangay Operator",
            password=self.password,
        )
        url = reverse("admin:accounts_user_change", args=[staff.pk])
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(superuser)
        self.assertContains(self.client.get(url), "Staff status")


    def test_profile_photo_upload_replacement_and_access(self):
        resident = self.make_user("maria")
        other = self.make_user("jose")
        profile_url = reverse("profile")
        edit_url = reverse("edit_profile")
        photo_url = reverse("profile_photo")
        self.assertRedirects(self.client.get(photo_url), f"{reverse('login')}?next={photo_url}")
        self.client.force_login(resident)
        self.assertContains(self.client.get(profile_url), "Default avatar")
        self.assertContains(self.client.get(edit_url), 'enctype="multipart/form-data"')
        details = {"full_name": resident.full_name, "email": resident.email}
        previous = None

        for color in ("red", "blue"):
            with self.subTest(color=color):
                upload = BytesIO()
                Image.new("RGB", (300, 200), color).save(upload, format="PNG")
                photo = SimpleUploadedFile("photo.png", upload.getvalue(), "image/png")
                self.assertRedirects(
                    self.client.post(edit_url, details | {"photo": photo}),
                    profile_url,
                )
                self.assertContains(self.client.get(profile_url), f'src="{photo_url}"')
                response = self.client.get(photo_url)
                self.assertEqual(response.headers["Content-Type"], "image/jpeg")
                self.assertIn("private", response.headers["Cache-Control"])
                self.assertNotEqual(response.content, previous)
                with Image.open(BytesIO(response.content)) as image:
                    self.assertEqual(image.size, (256, 256))
                previous = response.content

        invalid = SimpleUploadedFile("fake.png", b"invalid", "image/png")
        response = self.client.post(edit_url, details | {"photo": invalid})
        self.assertFormError(
            response.context["form"], "photo", "Upload a valid JPG, PNG, or WebP image."
        )
        self.assertEqual(self.client.get(photo_url).content, previous)
        self.assertRedirects(self.client.post(edit_url, details), profile_url)
        self.assertEqual(self.client.get(photo_url).content, previous)

        self.client.force_login(other)
        self.assertEqual(self.client.get(photo_url, {"user": resident.pk}).status_code, 404)
        self.assertContains(self.client.get(profile_url), "Default avatar")

    def test_profile_photo_clear_removes_photo_without_crashing(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)
        upload = BytesIO()
        Image.new("RGB", (200, 200), "green").save(upload, format="PNG")
        photo = SimpleUploadedFile("avatar.png", upload.getvalue(), "image/png")
        details = {"full_name": resident.full_name, "email": resident.email}

        self.assertRedirects(
            self.client.post(reverse("edit_profile"), details | {"photo": photo}),
            reverse("profile"),
        )
        self.assertEqual(self.client.get(reverse("profile_photo")).status_code, 200)

        clear_response = self.client.post(
            reverse("edit_profile"),
            details | {"photo-clear": "on"},
            follow=True,
        )
        self.assertRedirects(clear_response, reverse("profile"))
        self.assertContains(clear_response, "Default avatar")
        self.assertEqual(self.client.get(reverse("profile_photo")).status_code, 404)

    def test_registration_and_profile_validate_full_name_and_contact_number(self):
        bad_reg = self.client.post(
            reverse("register"),
            self.register_data(full_name="...", contact_number="not-a-phone"),
        )
        self.assertEqual(bad_reg.status_code, 200)
        self.assertIn("full_name", bad_reg.context["form"].errors)
        self.assertIn("contact_number", bad_reg.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

        resident = self.make_user("maria")
        self.client.force_login(resident)
        bad_profile = self.client.post(
            reverse("edit_profile"),
            {"full_name": "   ", "email": resident.email, "contact_number": "123"},
        )
        self.assertEqual(bad_profile.status_code, 200)
        self.assertIn("full_name", bad_profile.context["form"].errors)
        self.assertIn("contact_number", bad_profile.context["form"].errors)

        ok_profile = self.client.post(
            reverse("edit_profile"),
            {
                "full_name": "Maria Clara Santos",
                "email": resident.email,
                "contact_number": "+63 917-123-4567",
            },
        )
        self.assertRedirects(ok_profile, reverse("profile"))

    def test_security_headers_and_custom_403_template(self):
        resident = self.make_user("maria")
        self.client.force_login(resident)
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Error 403", status_code=403)
        self.assertContains(response, "Access denied", status_code=403)
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("Referrer-Policy"), "same-origin")
        csp = response.headers.get("Content-Security-Policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn("form-action 'self'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertIn("camera=()", response.headers.get("Permissions-Policy", ""))

        health = self.client.get(reverse("healthz"))
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.content, b"ok")
        self.assertEqual(self.client.post(reverse("healthz")).status_code, 405)

    def test_login_rate_limiting_blocks_brute_force_and_resets_on_success(self):
        user = self.make_user("maria")
        attacker_headers = {"HTTP_X_FORWARDED_FOR": "203.0.113.10"}

        for _ in range(5):
            res = self.client.post(
                reverse("login"),
                {"username": user.email, "password": "wrong-password"},
                **attacker_headers,
            )
            self.assertEqual(res.status_code, 200)

        blocked = self.client.post(
            reverse("login"),
            {"username": user.email, "password": self.password},
            **attacker_headers,
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, "Too many failed sign-in attempts", status_code=429)
        self.assertNotIn(SESSION_KEY, self.client.session)

        # Different IP can still sign in and resets its own counter on success
        clean_headers = {"HTTP_X_FORWARDED_FOR": "203.0.113.11"}
        self.client.post(
            reverse("login"),
            {"username": user.email, "password": "wrong-password"},
            **clean_headers,
        )
        ok = self.client.post(
            reverse("login"),
            {"username": user.email, "password": self.password},
            **clean_headers,
        )
        self.assertRedirects(ok, reverse("dashboard"), fetch_redirect_response=False)

    def test_registration_honeypot_and_rate_limiting_block_bots(self):
        bot_res = self.client.post(
            reverse("register"),
            self.register_data(website="https://spam.example"),
        )
        self.assertEqual(bot_res.status_code, 400)
        self.assertEqual(User.objects.count(), 0)

        ip_headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.7"}
        for idx in range(5):
            ok = self.client.post(
                reverse("register"),
                self.register_data(
                    username=f"resident{idx}",
                    email=f"resident{idx}@example.com",
                    full_name=f"Resident Number {idx}",
                ),
                **ip_headers,
            )
            self.assertRedirects(ok, reverse("login"))

        throttled = self.client.post(
            reverse("register"),
            self.register_data(
                username="resident_extra",
                email="resident_extra@example.com",
                full_name="Extra Resident",
            ),
            **ip_headers,
        )
        self.assertEqual(throttled.status_code, 429)
        self.assertEqual(User.objects.count(), 5)
