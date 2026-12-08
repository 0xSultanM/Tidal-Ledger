"""WP-0.7 + WP-1.1 auth tests.

Covers email login, safe ``next``, errors, logout, password validators, the
password-reset flow (console/locmem backend), profile editing, the cache-backed
login throttle, and admin-provisioned staff accounts.
"""

from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accounts.forms import LoginForm
from accounts.services import create_staff_account

User = get_user_model()

PASSWORD = "StrongPass123!"
NEW_PASSWORD = "NewStrongPass456!"


class LoginFlowTests(TestCase):
    def setUp(self):
        # The throttle counter lives in a module-level cache, so isolate tests.
        cache.clear()
        self.user = User.objects.create_user(
            email="manager@example.com",
            name="Manager One",
            password=PASSWORD,
        )
        self.login_url = reverse("accounts:auth_login")

    def test_valid_email_and_password_logs_in_and_redirects(self):
        response = self.client.post(
            self.login_url,
            {"email": "manager@example.com", "password": PASSWORD},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(
            self.client.session["_auth_user_id"], str(self.user.pk)
        )

    def test_safe_next_is_respected(self):
        response = self.client.post(
            self.login_url,
            {
                "email": "manager@example.com",
                "password": PASSWORD,
                "next": "/inventory/",
            },
        )
        self.assertRedirects(response, "/inventory/", fetch_redirect_response=False)

    def test_wrong_password_rerenders_with_form_error(self):
        response = self.client.post(
            self.login_url,
            {"email": "manager@example.com", "password": "wrong-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid email or password.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_user_is_rejected(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        response = self.client.post(
            self.login_url,
            {"email": "manager@example.com", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid email or password.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_external_next_is_ignored(self):
        response = self.client.post(
            self.login_url,
            {
                "email": "manager@example.com",
                "password": PASSWORD,
                "next": "https://evil.example.com/phish/",
            },
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_logout_clears_session_and_redirects(self):
        self.client.login(username="manager@example.com", password=PASSWORD)
        response = self.client.get(reverse("accounts:auth_logout"))
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_empty_post_shows_field_errors(self):
        response = self.client.post(self.login_url, {})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required.")

    def test_login_page_renders_field_component_and_next(self):
        response = self.client.get(f"{self.login_url}?next=/inventory/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="field')
        self.assertContains(response, 'autocomplete="email"')
        self.assertContains(response, 'autocomplete="current-password"')
        self.assertContains(response, 'name="next" value="/inventory/"')


class LoginFormTests(TestCase):
    def test_get_user_authenticates_with_email(self):
        User.objects.create_user(
            email="hr@example.com", name="HR", password=PASSWORD
        )
        form = LoginForm(
            data={"email": "hr@example.com", "password": PASSWORD}
        )
        self.assertTrue(form.is_valid(), form.errors)
        user = form.get_user(None)
        self.assertIsNotNone(user)
        self.assertEqual(user.email, "hr@example.com")

    def test_get_user_returns_none_for_bad_credentials(self):
        form = LoginForm(
            data={"email": "nobody@example.com", "password": "nope"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.get_user(None))


class PasswordValidatorTests(TestCase):
    def test_short_password_is_rejected(self):
        from django.contrib.auth.password_validation import validate_password

        with self.assertRaises(ValidationError):
            validate_password("short")

    def test_ten_plus_char_non_common_password_passes(self):
        from django.contrib.auth.password_validation import validate_password

        # 25 chars, not in the common-password list, not numeric.
        validate_password("mango-forest-2026-pass")


class LoginThrottleTests(TestCase):
    """Cache-backed counter: 5 failures per e-mail + IP, then a cool-down."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="throttle@example.com", name="Throttle", password=PASSWORD
        )
        self.login_url = reverse("accounts:auth_login")

    def _fail(self, email="throttle@example.com"):
        return self.client.post(
            self.login_url, {"email": email, "password": "not-the-password"}
        )

    def test_sixth_attempt_is_throttled_after_five_failures(self):
        for _ in range(5):
            self._fail()

        # Even the correct password is refused while the counter is over limit.
        response = self.client.post(
            self.login_url,
            {"email": "throttle@example.com", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Too many failed attempts")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_throttle_is_scoped_to_the_email(self):
        for _ in range(5):
            self._fail()

        User.objects.create_user(
            email="other@example.com", name="Other", password=PASSWORD
        )
        response = self.client.post(
            self.login_url,
            {"email": "other@example.com", "password": PASSWORD},
        )
        self.assertRedirects(response, "/", fetch_redirect_response=False)


class PasswordResetFlowTests(TestCase):
    """Reset request -> e-mail -> confirm -> new password (locmem backend)."""

    def setUp(self):
        mail.outbox = []
        cache.clear()
        self.user = User.objects.create_user(
            email="reset@example.com", name="Reset User", password=PASSWORD
        )

    def test_reset_form_page_renders(self):
        response = self.client.get(reverse("accounts:password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="field')

    def test_request_sends_reset_email(self):
        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "reset@example.com"},
        )
        self.assertRedirects(
            response,
            reverse("accounts:password_reset_done"),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["reset@example.com"])
        self.assertIn("password", message.subject.lower())
        self.assertIn(
            f"/reset/{urlsafe_base64_encode(force_bytes(self.user.pk))}/",
            message.body,
        )

    def test_unknown_email_does_not_send_or_reveal(self):
        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "nobody@example.com"},
        )
        self.assertRedirects(
            response,
            reverse("accounts:password_reset_done"),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_confirm_changes_password(self):
        uidb64 = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        url = reverse(
            "accounts:password_reset_confirm",
            kwargs={"uidb64": uidb64, "token": token},
        )

        # First GET stores the token in the session and redirects to the
        # token-free "set-password" URL (avoids leaking it via Referer).
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        set_password_url = response.url
        self.assertIn("set-password", set_password_url)

        response = self.client.post(
            set_password_url,
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        )
        self.assertRedirects(
            response,
            reverse("accounts:password_reset_complete"),
            fetch_redirect_response=False,
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertFalse(self.user.check_password(PASSWORD))


class ProfileTests(TestCase):
    """G4 — self-service name/phone edit; e-mail is read-only."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="profile@example.com",
            name="Old Name",
            phone="01700000000",
            password=PASSWORD,
        )
        self.profile_url = reverse("accounts:profile_edit")

    def test_profile_requires_login(self):
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)
        self.assertIn("next=", response.url)

    def test_profile_edit_persists_and_messages(self):
        self.client.force_login(self.user)
        response = self.client.post(
            self.profile_url,
            {"name": "New Name", "phone": "+880 1811 222333"},
            follow=True,
        )
        self.assertContains(response, "Your profile has been updated.")

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "New Name")
        self.assertEqual(self.user.phone, "+880 1811 222333")

    def test_email_is_displayed_but_not_editable(self):
        self.client.force_login(self.user)
        response = self.client.get(self.profile_url)
        self.assertContains(response, "profile@example.com")
        self.assertNotContains(response, 'name="email"')


class CreateStaffAccountTests(TestCase):
    """Admin-created accounts: unusable password + returned reset link."""

    def test_creates_user_with_unusable_password_and_reset_link(self):
        url = create_staff_account(
            "new.hire@example.com", "New Hire", "SUPPORT"
        )

        user = User.objects.get(email="new.hire@example.com")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.check_password(""))
        self.assertEqual(user.role, "SUPPORT")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)

        self.assertTrue(url.startswith("http"))
        self.assertIn("/reset/", url)
        self.assertNotIn("/set-password", url)  # token link, not the token-free form

        # The returned link is immediately usable by the reset confirm view.
        response = self.client.get(urlsplit(url).path)
        self.assertEqual(response.status_code, 302)
        self.assertIn("set-password", response.url)

    def test_unknown_role_is_rejected(self):
        with self.assertRaises(ValueError):
            create_staff_account("x@example.com", "X", "NOT_A_ROLE")
        self.assertFalse(User.objects.filter(email="x@example.com").exists())

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user(
            email="dup@example.com", name="Dup", password=PASSWORD
        )
        with self.assertRaises(ValueError):
            create_staff_account("dup@example.com", "Dup Two", "SUPPORT")