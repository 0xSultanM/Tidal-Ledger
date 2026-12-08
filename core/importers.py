"""WP-4.3 — one :class:`~core.csvio.ImportSpec` per importable module.

The generic engine (:mod:`core.csvio`) owns parsing, dry-run validation and the
single-transaction commit.  This module is the registry it consults: stock and
suppliers come from ``core.csvio`` (W7), customers/pipeline/ledger land here.

Field mappings follow 01 §4 exactly:

============  ===========================  ===============================
Module        Natural key                  Foreign keys resolved by
============  ===========================  ===============================
``stock``     ``sku``                      ``supplier`` → supplier name
``suppliers`` ``name``                     —
``customers`` ``email``                    —
``pipeline``  ``(title, customer_email)``  ``customer`` → customer email,
                                           ``owner`` → user email
``ledger``    ``(date, description,        ``user`` → user email
              amount)``
============  ===========================  ===============================

Composite keys use the engine's ``key_of`` / ``find_existing`` / ``existing_keys``
hooks: a duplicate natural key **updates** the existing row instead of creating
a second one (03 §3 WP-4.3 acceptance 2).
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model

from core.csvio import (
    STOCK_SPEC,
    SUPPLIER_SPEC,
    CsvFieldError,
    CsvRowError,
    ImportSpec,
    StubImportSpec,
    clean_text,
    parse_date,
    parse_decimal,
    parse_enum,
    parse_email,
)
from finance.models import FinanceType, LedgerEntry
from sales.models import SalesOpportunity, SalesStage
from support.models import Customer
from supplychain.models import Supplier

User = get_user_model()

MIN_AMOUNT = Decimal("0.01")


# ---------------------------------------------------------------------------
# Small coercion helpers
# ---------------------------------------------------------------------------
def _parse(errors: list[CsvFieldError], parser, value, column, *args, **kwargs):
    """Run one cell parser, collecting a :class:`CsvFieldError` per bad cell."""
    try:
        return parser(value, column, *args, **kwargs)
    except CsvFieldError as exc:
        errors.append(exc)
        return None


def resolve_customer(value, column: str = "customer") -> Customer | None:
    """Resolve a customer by email (natural key), or raise a cell error."""
    email = clean_text(value, column, max_length=254)
    if not email:
        return None
    customer = Customer.objects.filter(email__iexact=email).first()
    if customer is None:
        raise CsvFieldError(
            column,
            f"Unknown customer '{email}'. Import customers before pipeline rows.",
        )
    return customer


def resolve_user(value, column: str = "user") -> User | None:
    """Resolve a staff user by email, or raise a cell error."""
    email = clean_text(value, column, max_length=254)
    if not email:
        return None
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        raise CsvFieldError(column, f"Unknown user '{email}'.")
    return user


def resolve_supplier(value, column: str = "supplier") -> Supplier | None:
    """Resolve a supplier by name (mirrors ``core.csvio.resolve_supplier``)."""
    name = clean_text(value, column, max_length=200)
    if not name:
        return None
    supplier = Supplier.objects.filter(name__iexact=name).first()
    if supplier is None:
        raise CsvFieldError(
            column,
            f"Unknown supplier '{name}'. Create the supplier before importing.",
        )
    return supplier


# ---------------------------------------------------------------------------
# Customers — key: email
# ---------------------------------------------------------------------------
def _customer_label(row: dict) -> str:
    return str(row.get("name", "") or "").strip()


def _coerce_customer(row: dict) -> dict:
    errors: list[CsvFieldError] = []
    data: dict = {
        "name": _parse(
            errors, clean_text, row.get("name"), "name", max_length=150
        ),
        "email": _parse(errors, parse_email, row.get("email"), "email"),
    }
    if data["email"]:
        # Emails are case-insensitive; store one canonical spelling so a
        # re-import updates instead of tripping the unique constraint.
        data["email"] = str(data["email"]).lower()

    for name, max_length in (("company", 150), ("phone", 20), ("area", 60)):
        if name in row:
            data[name] = _parse(
                errors, clean_text, row.get(name), name, max_length=max_length
            )

    if "since" in row:
        data["since"] = _parse(errors, parse_date, row.get("since"), "since")

    if "notes" in row:
        data["notes"] = _parse(errors, clean_text, row.get("notes"), "notes")

    if errors:
        raise CsvRowError(errors)
    return data


CUSTOMER_SPEC = ImportSpec(
    key="customers",
    label="Customers",
    model=Customer,
    required_columns=("name", "email", "since"),
    optional_columns=("company", "phone", "area", "notes"),
    required_values=("name", "email", "since"),
    natural_key="email",
    coerce=_coerce_customer,
    row_label=_customer_label,
    description=(
        "name,company,email,phone,area,since,notes — duplicate emails update "
        "the existing customer."
    ),
)


# ---------------------------------------------------------------------------
# Pipeline — key: (title, customer email)
# ---------------------------------------------------------------------------
def _pipeline_key(data: dict) -> str:
    customer = data.get("customer")
    email = getattr(customer, "email", "") or ""
    title = str(data.get("title", "") or "").strip()
    return f"{title}|{email}" if title or email else ""


def _pipeline_label(row: dict) -> str:
    return str(row.get("title", "") or "").strip()


def _coerce_pipeline(row: dict) -> dict:
    errors: list[CsvFieldError] = []
    data: dict = {
        "customer": _parse(errors, resolve_customer, row.get("customer"), "customer"),
        "title": _parse(
            errors, clean_text, row.get("title"), "title", max_length=200
        ),
    }

    if "amount" in row:
        data["amount"] = _parse(
            errors, parse_decimal, row.get("amount"), "amount", minimum=MIN_AMOUNT
        )

    if "stage" in row:
        stage = _parse(errors, parse_enum, row.get("stage"), "stage", SalesStage)
        if stage:
            data["stage"] = stage

    if "expected_close_date" in row:
        data["expected_close_date"] = _parse(
            errors,
            parse_date,
            row.get("expected_close_date"),
            "expected_close_date",
        )

    if "owner" in row:
        data["owner"] = _parse(errors, resolve_user, row.get("owner"), "owner")

    if "closed_at" in row:
        data["closed_at"] = _parse(
            errors, parse_date, row.get("closed_at"), "closed_at"
        )

    if "lost_reason" in row:
        data["lost_reason"] = _parse(
            errors, clean_text, row.get("lost_reason"), "lost_reason",
            max_length=255,
        )

    if errors:
        raise CsvRowError(errors)
    return data


def _pipeline_find_existing(data: dict):
    customer = data.get("customer")
    title = data.get("title")
    if customer is None or not title:
        return None
    return (
        SalesOpportunity.objects.filter(customer=customer, title=title)
        .order_by("pk")
        .first()
    )


def _pipeline_existing_keys(rows: list[dict]) -> set[str]:
    pairs = {
        (row.get("title"), getattr(row.get("customer"), "pk", None))
        for row in rows
    }
    pairs = {(title, pk) for title, pk in pairs if title and pk}
    if not pairs:
        return set()

    present: set[tuple] = set()
    customers = sorted({pk for _title, pk in pairs})
    titles = sorted({title for title, _pk in pairs})
    for start in range(0, len(customers), 500):
        customer_chunk = customers[start : start + 500]
        for t_start in range(0, len(titles), 500):
            title_chunk = titles[t_start : t_start + 500]
            present.update(
                SalesOpportunity.objects.filter(
                    customer_id__in=customer_chunk, title__in=title_chunk
                ).values_list("title", "customer_id")
            )

    return {
        _pipeline_key(row)
        for row in rows
        if (
            row.get("title"),
            getattr(row.get("customer"), "pk", None),
        )
        in present
    }


PIPELINE_SPEC = ImportSpec(
    key="pipeline",
    label="Sales pipeline",
    model=SalesOpportunity,
    required_columns=(
        "customer",
        "title",
        "amount",
        "expected_close_date",
    ),
    optional_columns=("stage", "owner", "closed_at", "lost_reason"),
    required_values=("customer", "title", "amount", "expected_close_date"),
    natural_key="title",
    coerce=_coerce_pipeline,
    row_label=_pipeline_label,
    key_of=_pipeline_key,
    find_existing=_pipeline_find_existing,
    existing_keys=_pipeline_existing_keys,
    description=(
        "customer,title,amount,stage,expected_close_date,owner,closed_at,"
        "lost_reason — keyed by (title, customer email); owner is a user email."
    ),
)


# ---------------------------------------------------------------------------
# Ledger — key: (date, description, amount)
# ---------------------------------------------------------------------------
def _ledger_key(data: dict) -> str:
    entry_date = data.get("date")
    amount = data.get("amount")
    return "|".join(
        (
            entry_date.isoformat() if entry_date else "",
            str(data.get("description", "") or "").strip(),
            "" if amount is None else str(amount),
        )
    )


def _ledger_label(row: dict) -> str:
    return str(row.get("description", "") or "").strip()


def _coerce_ledger(row: dict) -> dict:
    errors: list[CsvFieldError] = []
    data: dict = {
        "type": _parse(errors, parse_enum, row.get("type"), "type", FinanceType),
        "amount": _parse(
            errors, parse_decimal, row.get("amount"), "amount", minimum=MIN_AMOUNT
        ),
        "date": _parse(errors, parse_date, row.get("date"), "date"),
        "description": _parse(
            errors, clean_text, row.get("description"), "description",
            max_length=255,
        ),
    }

    if "counterparty" in row:
        data["counterparty"] = _parse(
            errors, clean_text, row.get("counterparty"), "counterparty",
            max_length=100,
        )

    if "user" in row:
        data["user"] = _parse(errors, resolve_user, row.get("user"), "user")

    # Traceability links are created by the finance services, never by a CSV.
    for column in ("payable", "receivable", "payroll_run"):
        if column in row and str(row.get(column, "") or "").strip():
            errors.append(
                CsvFieldError(
                    column,
                    "Leave this column blank; the finance service creates the "
                    "link.",
                )
            )

    if errors:
        raise CsvRowError(errors)
    return data


def _ledger_find_existing(data: dict):
    if not data.get("date") or not data.get("description"):
        return None
    return (
        LedgerEntry.objects.filter(
            date=data.get("date"),
            description=data.get("description"),
            amount=data.get("amount"),
        )
        .order_by("pk")
        .first()
    )


def _ledger_existing_keys(rows: list[dict]) -> set[str]:
    dates = sorted({row.get("date") for row in rows if row.get("date")})
    if not dates:
        return set()

    present: set[tuple] = set()
    for start in range(0, len(dates), 500):
        present.update(
            LedgerEntry.objects.filter(date__in=dates[start : start + 500])
            .values_list("date", "description", "amount")
        )

    return {
        _ledger_key(row)
        for row in rows
        if (row.get("date"), row.get("description"), row.get("amount")) in present
    }


LEDGER_SPEC = ImportSpec(
    key="ledger",
    label="Ledger entries",
    model=LedgerEntry,
    required_columns=("type", "amount", "date", "description"),
    optional_columns=(
        "counterparty",
        "user",
        "payable",
        "receivable",
        "payroll_run",
    ),
    required_values=("type", "amount", "date", "description"),
    natural_key="description",
    coerce=_coerce_ledger,
    row_label=_ledger_label,
    key_of=_ledger_key,
    find_existing=_ledger_find_existing,
    existing_keys=_ledger_existing_keys,
    description=(
        "type,amount,date,description,counterparty,user — keyed by "
        "(date, description, amount); payable/receivable/payroll_run must be "
        "blank."
    ),
)


# ---------------------------------------------------------------------------
# Registry (the one the generic screen reads)
# ---------------------------------------------------------------------------
IMPORT_SPECS: dict[str, ImportSpec | StubImportSpec] = {
    spec.key: spec
    for spec in (STOCK_SPEC, SUPPLIER_SPEC, CUSTOMER_SPEC, PIPELINE_SPEC, LEDGER_SPEC)
}

#: Per-app shortcut module -> (import type key, URL name it is mounted as).
APP_IMPORTS = {
    "inventory": ("stock", "stock_import"),
    "supplychain": ("suppliers", "supplier_import"),
    "support": ("customers", "customer_import"),
    "sales": ("pipeline", "pipeline_import"),
    "finance": ("ledger", "ledger_import"),
}


def get_spec(key: str) -> ImportSpec | StubImportSpec | None:
    """Return the registered spec for a URL type key (five live modules)."""
    return IMPORT_SPECS.get(str(key).strip().lower())