"""Session auth views — login/logout, password reset, profile (WP-1.1).

No self-service signup: accounts are provisioned by an administrator (see
``accounts.services.create_staff_account``) and the ``/signup/`` route stays a
stub.

Login hardening
---------------
A small cache-backed counter throttles credential attempts to
``settings.LOGIN_THROTTLE_ATTEMPTS`` (default 5) per e-mail + client IP within
``settings.LOGIN_THROTTLE_WINDOW`` seconds (default 300). It needs no new
dependency: Django's default ``LocMemCache`` is enough for the single-process
demo, and the counter is cleared on a successful login. The message is generic
so it never reveals whether the address exists.

Safe redirect policy
--------------------
``?next=`` is honoured only when ``url_has_allowed_host_and_scheme`` accepts it;
otherwise the user lands on their role home (the dashboard for now — WP-1.6
replaces the dashboard shell).
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

from core.views_global import stub_page

from .forms import LoginForm, ProfileForm


def _safe_next(request):
    """Return a same-origin ``next`` target, or ``""`` when unsafe/missing."""
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return ""
    return next_url


def _landing_url(user=None):
    """Where a signed-in user lands when there is no safe ``next``.

    The dashboard is role-aware today; WP-1.6 replaces its shell without
    changing this entry point.
    """
    return reverse("dashboard:home_view")


def _client_ip(request):
    """Best-effort client IP; trust the first hop of ``X-Forwarded-For``."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def _throttle_key(request):
    """Counter key scoped to the submitted e-mail + client IP."""
    email = (request.POST.get("email") or "").strip().lower()
    return f"accounts:login-attempts:{email}:{_client_ip(request)}"


@require_http_methods(["GET", "POST"])
def login_view(request):
    next_url = _safe_next(request)

    if request.user.is_authenticated:
        return redirect(next_url or _landing_url(request.user))

    form = LoginForm(request.POST if request.method == "POST" else None)

    if request.method == "POST":
        key = _throttle_key(request)
        attempts = cache.get(key, 0)

        if attempts >= settings.LOGIN_THROTTLE_ATTEMPTS:
            form.add_error(
                None,
                "Too many failed attempts. Please wait a few minutes and try again.",
            )
        elif form.is_valid():
            user = form.get_user(request)
            if user is not None and user.is_active:
                cache.delete(key)
                login(request, user)
                return redirect(next_url or _landing_url(user))
            # Well-formed credentials that did not authenticate (wrong
            # password or inactive account): count it, then show one generic,
            # non-enumerating error.
            cache.set(
                key,
                attempts + 1,
                timeout=settings.LOGIN_THROTTLE_WINDOW,
            )
            form.add_error(None, "Invalid email or password.")

    return render(
        request,
        "accounts/login.html",
        {"form": form, "next": next_url},
    )


@require_http_methods(["GET", "POST"])
def logout_view(request):
    logout(request)
    return redirect(settings.LOGOUT_REDIRECT_URL)


@login_required
@require_http_methods(["GET", "POST"])
def profile_view(request):
    """G4 — edit the current user's name and phone; e-mail is read-only."""
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("accounts:profile_edit")
    return render(request, "accounts/profile.html", {"form": form})


# Signup is intentionally a stub: accounts are admin-created (01 §4.1).
signup_view = stub_page(
    "Create an account", name="signup_view", requires_login=False
)


# ---------------------------------------------------------------------------
# Password reset (offline console backend; templates live in templates/accounts)
# ---------------------------------------------------------------------------
password_reset_view = PasswordResetView.as_view(
    template_name="accounts/password_reset_form.html",
    email_template_name="accounts/password_reset_email.html",
    subject_template_name="accounts/password_reset_subject.txt",
    success_url=reverse_lazy("accounts:password_reset_done"),
)

password_reset_done_view = PasswordResetDoneView.as_view(
    template_name="accounts/password_reset_done.html",
)

password_reset_confirm_view = PasswordResetConfirmView.as_view(
    template_name="accounts/password_reset_confirm.html",
    success_url=reverse_lazy("accounts:password_reset_complete"),
)

password_reset_complete_view = PasswordResetCompleteView.as_view(
    template_name="accounts/password_reset_complete.html",
)