# Testing

The Django suite is the submission's primary evidence: every route in
`planning/01-architecture.md` §6 is mapped to a role test, money flows are
asserted in `core/tests/test_money_trail.py`, and the CRM story is asserted in
`core/tests/test_crm_story.py`. The suite must stay green, fast, and free of
skips (`0 skipped`); do not add `@skip`/`expectedFailure` to make a wave pass.

## How to run

```bash
# Whole suite, fast test settings (the canonical command)
.venv/bin/python manage.py test --settings=config.settings_test

# Same through the wrapper (forwards labels/options)
bash scripts/test.sh
bash scripts/test.sh inventory
bash scripts/test.sh finance.tests.test_aging

# One app / one module
.venv/bin/python manage.py test inventory --settings=config.settings_test
.venv/bin/python manage.py test support.tests.test_inbox --settings=config.settings_test

# Full gate: check + migrate + seed minimal + drift + suite + CSS guard
bash scripts/verify.sh
```

Useful flags:

| Flag | When |
|---|---|
| `--shuffle` | Re-run in a random order to catch hidden test coupling. |
| `--timing` | Print the slowest tests (`--timing` implies `-v 2`). |
| `--parallel` | Opt-in only; SQLite in-memory is fast enough serially. |
| `--debug-mode` | Re-enable `DEBUG=True` while poking at a 500. |
| `--keepdb` | Keep the (in-memory) test database between runs; rarely useful. |

Measured on the demo laptop at WP-5.3 (2026-12-08): **787 tests in 8.3 s**
with `config.settings_test`, versus **457.9 s** for the same suite under
production PBKDF2 hashing. The <90 s acceptance gate has ~10× headroom; the
test count grows with later waves, the wall-clock budget does not.

## `config/settings_test.py`

The module imports `config.settings` and changes only what makes tests slow or
network-bound. Production settings are untouched:

| Setting | Test value | Why |
|---|---|---|
| `PASSWORD_HASHERS` | `MD5PasswordHasher` | PBKDF2 costs ~0.5–1 s per hash; `RoleTestCase` creates five users per test. MD5 is test-only and never used by `runserver` or a deploy. |
| `EMAIL_BACKEND` | `locmem` | Guarantees `django.core.mail.outbox` works and no test can open an SMTP socket, even with `EMAIL_HOST_USER` exported. |
| `DEBUG` | `False` | Exercises production-style error handling; a broken view raises a real 500 instead of an HTML debug page. |
| Database | Django's default in-memory SQLite test DB | Each run starts from migrations in memory and is destroyed afterwards; no `db.sqlite3` is touched. |

Never import `config.settings_test` from application code, `manage.py`,
`scripts/run.sh`, or the deploy kit. Only the `test` command and
`scripts/test.sh` / `scripts/verify.sh` point at it.

## Test harness and coverage matrix

Every app's role test imports its route list from `core/tests/route_matrix.py`
and calls `assert_route_matrix` for each name. `core/tests/test_routes.py`
then proves that the union of the per-app lists equals
`core.gating.ROLE_ROUTES`, and that every leaf URL name in the project is in
`ROLE_ROUTES` (currently **124 routes, 124 mapped, 0 untested**; the assertion,
not this number, is the contract).

| App | Role test | Routes |
|---|---|---|
| accounts | `accounts/tests/test_roles.py` | 8 |
| core | `core/tests/test_routes.py` (core has no separate role file) | 6 |
| dashboard | `dashboard/tests/test_roles.py` | 11 |
| inventory | `inventory/tests/test_roles.py` | 9 |
| supplychain | `supplychain/tests/test_roles.py` | 10 |
| finance | `finance/tests/test_roles.py` | 27 |
| support | `support/tests/test_roles.py` | 22 |
| sales | `sales/tests/test_roles.py` | 12 |
| automation | `automation/tests/test_roles.py` | 19 |

The matrix itself is `core/gating.py::ROLE_ROUTES` (01 §5 / 02 §2.4). Allowed
roles must get 200/302; every other authenticated role must get an explicit
403; anonymous visitors must redirect to `/login/` unless the route is public
(login/signup/password reset and the token-gated intake webhooks).

`core/tests/base.py::RoleTestCase` provides:

```python
self.login_as("MANAGER")                 # force_login as the seeded role user
self.url_of("inventory:stock_list")      # reverse() shim
self.assert_role_matrix(url, allowed=["MANAGER", "HR_FINANCE"])
```

Use `RoleTestCase` for role/permission tests. Business data (stock, invoices,
tickets) still belongs in each suite's own fixture setup — there is no global
fixture that knows every app's schema. Keep fixture dates relative to
`timezone.localdate()`/`timezone.now()`, or pass an explicit `as_of`/`today`
argument when the service supports one.

## Query budgets

WP rules (03 §2.7) that the suite enforces today:

- Dashboard/list views: `assertNumQueries(n)` with **n ≤ 15**; the dashboard
  shell has a per-role budget.
- `/api/dashboard/*.json`: payload is generated in **≤ 2 queries per card**
  and must answer in **< 2 s** on `--scale minimal`; endpoints are cached for
  3 s in locmem, so tests that assert query counts clear the cache first.
- Poll endpoints (`/_poll/`, `/support/poll.json`): cheap counts only; they
  must not load full lists.

A new list/dashboard view should ship with a query assertion, not just a 200.

## E2E (Playwright)

The browser suite is separate from Django's `manage.py test` and is owned by
lane A (`e2e/**`). Feature lanes request specs through
`planning/blockers-A.md`; they do not add Playwright files.

```bash
cd e2e
npx playwright test                      # both projects, one worker
npx playwright test tests/06_tickets.spec.ts --project=desktop
```

`playwright.config.ts` starts `bash scripts/run.sh` (Django + `runworker`) and
reuses an existing server outside CI. It runs one worker because the Django dev
server and SQLite are shared state. E2E is not part of `scripts/verify.sh` and
does not need `config.settings_test`.

## Troubleshooting

**Suite is slow (several minutes).** You are almost certainly running without
`--settings=config.settings_test`, so every user creation pays PBKDF2. Confirm
with `--timing`; the fix is the settings flag, never weakening
`config/settings.py`.

**`database is locked` / `SQLITE_BUSY`.** The test runner uses an in-memory
database, so BUSY in tests usually means a second process (a stale
`runserver`, Playwright's `webServer`, or `runworker`) is holding the dev
`db.sqlite3`. Stop those processes and re-run. Dev SQLite uses WAL and
`timeout=20`; do not raise it to mask a leaked process.

**A view returns 500 that used to show a debug page.** That is expected with
`DEBUG=False`. Re-run the single test with `--debug-mode`, or open the failing
test's traceback.

**`mail.outbox` is empty.** The test must run under `config.settings_test` (or
`override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")`).
Some suites also reset `mail.outbox = []` in `setUp` because outbox state is
process-wide.

**Order-dependent failures.** Reproduce with
`manage.py test --settings=config.settings_test --shuffle`; a pass in isolation
but failure in a shuffle means module-level mutable state (cache, outbox,
`random`, `freezegun`-style patching) leaked between tests.

**Role test says 302 where 403 was expected.** Check `core/gating.py` — the
middleware is the single source of truth, and the route may legitimately
redirect (for example POST-only routes or a detail page that 404s/redirects
before the permission check). Fix the mapping in `core/tests/route_matrix.py`
only with the core owner; do not weaken the per-app test.

**`makemigrations --check` fails while tests pass.** A model changed without a
migration; run `manage.py makemigrations <app>` with the explicit app label
(never bare `makemigrations`).