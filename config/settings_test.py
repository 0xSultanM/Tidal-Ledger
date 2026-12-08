"""Test-only settings (WP-5.3, 03 §3).

The production settings stay untouched: this module imports them and only
relaxes the parts that make the suite slow or network-dependent.

Usage::

    python manage.py test --settings=config.settings_test
    bash scripts/test.sh          # already points here

What changes and why:
* ``PASSWORD_HASHERS`` — PBKDF2 (~600 ms per hash on the demo laptop) is
  deliberately expensive in production, but every ``RoleTestCase`` creates
  five users and many suites create more. MD5 keeps production security
  intact while making 750+ tests finish in seconds.
* ``EMAIL_BACKEND`` — ``locmem`` guarantees ``mail.outbox`` works and no
  test can ever open an SMTP socket, even if ``EMAIL_HOST_USER`` is exported
  in the developer's shell.
* ``DEBUG=False`` — tests run the same code path as production error
  handling; a failing view surfaces as a real 500 instead of a debug page.
* SQLite already runs the test database in memory (Django's default for
  SQLite), so no separate ``DATABASES`` override is needed.
"""

from .settings import *  # noqa: F401,F403

# Fast, non-production hasher. Never import this module from production code.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Guarantee an offline, inspectable mailbox (``django.core.mail.outbox``).
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

DEBUG = False