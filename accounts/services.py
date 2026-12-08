"""Accounts business logic (plain functions, idempotent and status-guarded).

Account-creation decision (01 §4.1, WP-1.1)
-------------------------------------------
There is **no self-service signup**: ``/signup/`` stays a stub. A MANAGER (or a
superuser) provisions staff logins through :func:`create_staff_account`. The new
user is saved with an **unusable password** (``set_unusable_password()``), so the
account can never be guessed or signed into until the person chooses their own
password through Django's standard reset flow.

Because the demo/production path is offline-friendly and the mail backend may
simply be the console, this service deliberately **does not send e-mail**. It
returns the absolute password-reset URL instead; the caller (an admin screen, a
management command, or a human) decides how to hand the link over. That keeps
the function deterministic, testable, and free of an SMTP dependency.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

User = get_user_model()

DEFAULT_SITE_URL = "http://localhost:8000"


def build_password_reset_url(user):
    """Return the absolute single-use password-reset URL for ``user``.

    ``django.contrib.auth.tokens.default_token_generator`` produces a token
    that is invalidated once the password changes, matching Django's own
    ``PasswordResetView`` contract.
    """
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse(
        "accounts:password_reset_confirm",
        kwargs={"uidb64": uidb64, "token": token},
    )
    base = getattr(settings, "SITE_URL", DEFAULT_SITE_URL).rstrip("/")
    return f"{base}{path}"


def create_staff_account(email, name, role):
    """Create a staff login with an unusable password and return its reset URL.

    Parameters are the three fields an administrator knows up front:
    ``email`` (the login identifier), ``name``, and ``role`` (a
    :class:`accounts.models.User.Role` value). The account is active but cannot
    be authenticated until the reset link is used.

    Raises ``ValueError`` for a missing/duplicate e-mail or an unknown role so
    callers get a clear error instead of an ``IntegrityError``.
    """
    if not email:
        raise ValueError("An email address is required.")

    email = User.objects.normalize_email(email)

    valid_roles = {choice.value for choice in User.Role}
    if str(role) not in valid_roles:
        raise ValueError(f"Unknown role: {role!r}")

    if User.objects.filter(email__iexact=email).exists():
        raise ValueError(f"A user with email {email!r} already exists.")

    user = User(
        email=email,
        name=name,
        role=str(role),
        is_active=True,
        is_staff=False,
    )
    user.set_unusable_password()
    user.save()

    return build_password_reset_url(user)