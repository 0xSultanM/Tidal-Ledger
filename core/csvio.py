"""Model-agnostic CSV import/export engine (G5, 01 §2.9).

The engine is intentionally small: a module declares an :class:`ImportSpec`
(columns, model, natural key, per-cell coercion) and the shared view walks the
upload → dry-run → confirm flow.  Nothing here knows about HTTP forms; the
only HTTP object is the :func:`write_csv` response helper.

Design rules carried from the planning docs:

* **Dry-run first.** ``validate_rows()`` returns one :class:`RowResult` per
  data row with ``CellError`` objects carrying ``number + column + message``.
  Nothing is written until ``commit_rows()`` is called.
* **One transaction.** ``commit_rows()`` wraps every create/update in a single
  ``transaction.atomic()`` block; an unexpected error rolls the whole batch
  back and is returned as ``CommitResult.error``.
* **Natural keys, not database ids.** FKs in CSVs are names/emails (04 §6).
  Specs resolve them during ``coerce()`` and raise a column-level error when
  the target does not exist.
* **UTF-8 at both ends.** Uploads are decoded with ``utf-8-sig`` (BOM-safe) and
  exports start with a BOM so Excel opens Bengali text correctly.

Per-module wiring lives in :mod:`core.importers` (WP-4.3): ``stock`` and
``suppliers`` are defined here, the three model specs with composite or
resolved-key logic (``customers``, ``pipeline``, ``ledger``) live there.  The
registry is re-exported so views only ever ask for ``get_spec(type_key)``.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import StreamingHttpResponse

from inventory.models import StockItem, StockStatus
from supplychain.models import Supplier, SupplierKind

# ---------------------------------------------------------------------------
# Limits (bounded session state: 2 MB upload, 5 000 data rows)
# ---------------------------------------------------------------------------
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5_000
MAX_PENDING_IMPORTS = 3
SQLITE_IN_CHUNK = 500

ENCODING = "utf-8-sig"


class CsvImportError(Exception):
    """File-level problem (encoding, size, duplicate/blank headers)."""


class CsvFieldError(ValueError):
    """One bad cell: ``column`` is the CSV header, text is user-facing."""

    def __init__(self, column: str, message: str):
        self.column = column
        self.message = message
        super().__init__(f"{column}: {message}")


class CsvRowError(ValueError):
    """Several bad cells on the same row (lets the dry-run show them all)."""

    def __init__(self, errors: Sequence[CsvFieldError]):
        self.errors = list(errors)
        super().__init__("; ".join(str(err) for err in self.errors))


class CsvRow(dict):
    """A CSV data row that remembers its physical line number.

    Subclassing ``dict`` keeps ``spec.coerce(row)`` and test code natural
    (``row["sku"]``) while ``row.number`` gives the exact line to report.
    """

    def __init__(self, values: dict[str, Any] | None = None, number: int = 0):
        super().__init__(values or {})
        self.number = number

    def __repr__(self):  # pragma: no cover - debugging aid
        return f"CsvRow(number={self.number}, {dict.__repr__(self)})"


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CellError:
    """One row/column problem, e.g. ``Row 4 · quantity: Enter a whole number``."""

    number: int
    column: str
    message: str

    def __str__(self) -> str:
        return f"Row {self.number} · {self.column}: {self.message}"


@dataclass
class RowResult:
    """Validation outcome for one CSV data row."""

    number: int
    label: str
    data: dict[str, Any] = field(default_factory=dict)
    errors: list[CellError] = field(default_factory=list)
    action: str = "create"  # "create" | "update"
    exists: bool = False

    @property
    def is_valid(self) -> bool:
        return not self.errors

    @property
    def committable(self) -> bool:
        """Valid rows are committable; invalid rows are always skipped."""
        return self.is_valid and bool(self.data)


@dataclass
class CommitResult:
    """Summary of one confirmed import (``error`` means nothing was written)."""

    created: int = 0
    updated: int = 0
    skipped: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def total(self) -> int:
        return self.created + self.updated


# ---------------------------------------------------------------------------
# Import spec contract
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ImportSpec:
    """Everything the generic engine needs to import one model.

    ``required_columns`` / ``optional_columns`` validate the *header*.
    ``required_values`` validate cells that must be non-empty on every row.
    ``coerce`` receives the raw row dict and returns model-ready values,
    raising ``CsvFieldError`` / ``CsvRowError`` for bad cells.  Foreign keys
    are resolved to model instances there.
    """

    key: str
    label: str
    model: type
    required_columns: tuple[str, ...]
    optional_columns: tuple[str, ...]
    natural_key: str
    coerce: Callable[[dict], dict]
    row_label: Callable[[dict], str]
    required_values: tuple[str, ...] = ()
    allow_update: bool = True
    description: str = ""
    # -- Optional hooks for composite / resolved natural keys (WP-4.3) ------
    #: Derive the duplicate-detection key from coerced data. When omitted the
    #: key is ``data[natural_key]`` and that name must be a model field.
    key_of: Callable[[dict], str] | None = None
    #: Return the existing instance for a coerced row (composite keys cannot
    #: be expressed as a single ``filter(**{natural_key: key})``).
    find_existing: Callable[[dict], Any | None] | None = None
    #: Return which of the coerced rows already exist (batch, 500-key chunks).
    existing_keys: Callable[[list[dict]], set[str]] | None = None

    @property
    def available(self) -> bool:
        return True

    @property
    def columns(self) -> tuple[str, ...]:
        """Header order used by the upload screen and sample-CSV hint."""
        return tuple(self.required_columns) + tuple(self.optional_columns)


@dataclass(frozen=True)
class StubImportSpec:
    """A registered import type whose model wiring lands in a later wave."""

    key: str
    label: str
    message: str
    available: bool = False


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def read_csv(file) -> tuple[list[str], list[CsvRow], str]:
    """Read an uploaded CSV into ``(headers, rows, encoding)``.

    Accepts a Django ``UploadedFile`` or any file-like object whose ``read()``
    returns ``bytes`` or ``str``.  UTF-8 with or without a BOM is supported;
    a non-UTF-8 file gets a friendly :class:`CsvImportError`.
    """
    declared_size = getattr(file, "size", None)
    if declared_size is not None and declared_size > MAX_UPLOAD_BYTES:
        raise CsvImportError(
            f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )

    raw = file.read()
    if isinstance(raw, str):
        text = raw
        encoding = "utf-8"
    else:
        if len(raw) > MAX_UPLOAD_BYTES:
            raise CsvImportError(
                f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
            )
        try:
            text = raw.decode(ENCODING)
        except UnicodeDecodeError as exc:
            raise CsvImportError(
                "The file must be UTF-8 encoded (Excel: Save as → CSV UTF-8)."
            ) from exc
        encoding = ENCODING

    if not text.strip():
        raise CsvImportError("The uploaded file is empty.")

    if len(text.encode("utf-8")) > MAX_UPLOAD_BYTES:
        raise CsvImportError(
            f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )

    # Normalise line endings so csv.DictReader sees RFC 4180 rows on every OS.
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel

    reader = csv.DictReader(io.StringIO(text, newline=""), dialect=dialect)
    raw_headers = reader.fieldnames or []
    headers = [str(header).strip() for header in raw_headers]

    if not headers:
        raise CsvImportError("The file has no header row.")
    if any(not header for header in headers):
        raise CsvImportError("One or more column headers are blank.")

    duplicates = sorted(
        {header for header in headers if headers.count(header) > 1}
    )
    if duplicates:
        raise CsvImportError(
            "Duplicate column header(s): " + ", ".join(duplicates) + "."
        )

    # Map the raw header spelling (possibly padded with spaces) to the clean
    # header so coerce() sees exactly the names in the spec.
    key_map = dict(zip(raw_headers, headers))
    rows: list[CsvRow] = []

    for raw_row in reader:
        extra_values = raw_row.get(None) or []
        if any(str(value).strip() for value in extra_values):
            raise CsvImportError(
                f"Row {reader.line_num} has more values than the header."
            )

        values = {
            key_map.get(key, str(key)): ("" if value is None else value)
            for key, value in raw_row.items()
            if key is not None
        }
        if not any(str(value).strip() for value in values.values()):
            continue  # blank separator line

        rows.append(CsvRow(values, number=reader.line_num))
        if len(rows) > MAX_ROWS:
            raise CsvImportError(
                f"The file has more than {MAX_ROWS:,} data rows. "
                "Split it into smaller files."
            )

    if not rows:
        raise CsvImportError("The file has a header but no data rows.")

    return headers, rows, encoding


def validate_headers(spec: ImportSpec, headers: Sequence[str]) -> list[str]:
    """Return file-level header errors (reported once, never per row)."""
    known = set(spec.required_columns) | set(spec.optional_columns)
    errors: list[str] = []

    for column in spec.required_columns:
        if column not in headers:
            errors.append(f'Missing required column "{column}".')

    for header in headers:
        if header not in known:
            errors.append(f'Unknown column "{header}".')

    return errors


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_rows(spec: ImportSpec, rows: Iterable[CsvRow | dict]) -> list[RowResult]:
    """Validate every row, reporting each bad cell by row + column.

    Duplicate natural keys are handled in two places: repeated keys *inside*
    the file are always errors (the first occurrence wins), while keys already
    in the database are marked ``action="update"`` when the spec allows
    updates (01 §2.9 "duplicates matched by SKU/email").  A spec with
    ``allow_update=False`` reports the database duplicate as a cell error.
    """
    results: list[RowResult] = []
    seen_keys: dict[str, int] = {}

    for raw_row in rows:
        number = int(getattr(raw_row, "number", 0) or 0)
        values = dict(raw_row)
        errors: list[CellError] = []

        for column in spec.required_values:
            if not str(values.get(column, "") or "").strip():
                errors.append(
                    CellError(number, column, "This field is required.")
                )

        data: dict[str, Any] = {}
        try:
            data = spec.coerce(values) or {}
        except CsvRowError as exc:
            errors.extend(
                CellError(number, err.column, err.message) for err in exc.errors
            )
        except CsvFieldError as exc:
            errors.append(CellError(number, exc.column, exc.message))
        except (TypeError, ValueError) as exc:
            errors.append(CellError(number, spec.natural_key, str(exc)))

        label = _safe_label(spec, data or values, number)
        result = RowResult(number=number, label=label, data=data, errors=errors)

        key_value = _natural_key_value(spec, data, values)
        if key_value and not errors:
            if key_value in seen_keys:
                result.errors.append(
                    CellError(
                        number,
                        spec.natural_key,
                        (
                            f"Duplicate {spec.natural_key} '{key_value}' in this "
                            f"file (first seen on row {seen_keys[key_value]})."
                        ),
                    )
                )
            else:
                seen_keys[key_value] = number

        results.append(result)

    _mark_existing_rows(spec, results)
    return results


def _natural_key_value(
    spec: ImportSpec, data: dict, raw: dict
) -> str:
    if spec.key_of is not None and data:
        return str(spec.key_of(data) or "").strip()
    value = data.get(spec.natural_key) if data else raw.get(spec.natural_key)
    return str(value).strip() if value not in (None, "") else ""


def _safe_label(spec: ImportSpec, row: dict, number: int) -> str:
    try:
        label = str(spec.row_label(row) or "").strip()
    except Exception:  # a label must never break validation
        label = ""
    return label or f"Row {number}"


def _chunks(values: Sequence[str], size: int = SQLITE_IN_CHUNK):
    for start in range(0, len(values), size):
        yield values[start : start + size]


def _mark_existing_rows(spec: ImportSpec, results: Sequence[RowResult]) -> None:
    """One query per 500 keys: detect duplicates against the database."""
    if spec.existing_keys is not None:
        coerced = [result.data for result in results if result.is_valid and result.data]
        existing = spec.existing_keys(coerced) if coerced else set()
    else:
        keys = [
            key
            for result in results
            if result.is_valid
            for key in [_natural_key_value(spec, result.data, {})]
            if key
        ]
        if not keys:
            return

        existing = set()
        lookup = f"{spec.natural_key}__in"
        for chunk in _chunks(sorted(set(keys))):
            existing.update(
                str(value)
                for value in spec.model.objects.filter(**{lookup: chunk})
                .values_list(spec.natural_key, flat=True)
            )

    for result in results:
        if not result.is_valid:
            continue
        key = _natural_key_value(spec, result.data, {})
        if key not in existing:
            continue

        result.exists = True
        result.action = "update"
        if not spec.allow_update:
            result.errors.append(
                CellError(
                    result.number,
                    spec.natural_key,
                    f"{spec.natural_key} '{key}' already exists in the database.",
                )
            )


# ---------------------------------------------------------------------------
# Committing
# ---------------------------------------------------------------------------
def commit_rows(
    spec: ImportSpec,
    rows: Iterable[RowResult | CsvRow | dict],
    dry_run_state: dict | None = None,
) -> CommitResult:
    """Create/update valid rows inside one transaction.

    ``rows`` may be the ``RowResult`` list returned by :func:`validate_rows`
    or raw rows (which are validated here).  ``dry_run_state`` is the session
    payload from the review step; when it carries ``type``/``row_count`` the
    function refuses a stale or cross-type confirmation.  Any exception rolls
    the whole batch back and is returned in ``CommitResult.error``.
    """
    items = list(rows)
    if items and not isinstance(items[0], RowResult):
        items = validate_rows(spec, items)  # type: ignore[arg-type]

    results = [item for item in items if isinstance(item, RowResult)]
    valid = [result for result in results if result.committable]
    skipped = len(results) - len(valid)

    if dry_run_state:
        expected_type = dry_run_state.get("type")
        if expected_type and expected_type != spec.key:
            return CommitResult(
                skipped=skipped,
                error="This preview belongs to a different import type.",
            )
        expected_count = dry_run_state.get("row_count")
        if expected_count is not None and int(expected_count) != len(results):
            return CommitResult(
                skipped=skipped,
                error=(
                    "The upload changed since the preview. "
                    "Upload the file again to re-validate it."
                ),
            )

    if not valid:
        return CommitResult(skipped=skipped)

    created = updated = 0
    try:
        with transaction.atomic():
            for result in valid:
                key = _natural_key_value(spec, result.data, {})
                if not key:
                    raise ValueError(
                        f"Row {result.number} has no {spec.natural_key}."
                    )

                defaults = {
                    name: value
                    for name, value in result.data.items()
                    # Composite-key specs carry no key column in their data;
                    # simple specs re-use ``natural_key`` as the model field.
                    if spec.key_of is not None or name != spec.natural_key
                }
                existing = (
                    spec.find_existing(result.data)
                    if spec.find_existing is not None
                    else spec.model.objects.filter(**{spec.natural_key: key})
                    .order_by("pk")
                    .first()
                )
                if existing is not None:
                    for name, value in defaults.items():
                        setattr(existing, name, value)
                    existing.save()
                    updated += 1
                else:
                    create_values = dict(defaults)
                    if spec.key_of is None:
                        create_values[spec.natural_key] = key
                    spec.model.objects.create(**create_values)
                    created += 1
    except Exception as exc:  # noqa: BLE001 - rollback is the contract
        return CommitResult(
            skipped=skipped,
            error=f"Import rolled back: {type(exc).__name__}: {exc}",
        )

    return CommitResult(created=created, updated=updated, skipped=skipped)


# ---------------------------------------------------------------------------
# Writing (UTF-8 BOM for Excel, Bengali-safe)
# ---------------------------------------------------------------------------
def csv_stream(
    header: Sequence[str], rows: Iterable[dict | Sequence]
) -> Iterable[str]:
    """Yield a BOM-prefixed RFC 4180 CSV, one chunk at a time."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(list(header))
    yield "\ufeff" + buffer.getvalue()

    buffer.seek(0)
    buffer.truncate(0)
    for row in rows:
        if isinstance(row, dict):
            writer.writerow([row.get(column, "") for column in header])
        else:
            writer.writerow(row)
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)


def write_csv(
    header: Sequence[str],
    rows: Iterable[dict | Sequence],
    filename: str = "export.csv",
) -> StreamingHttpResponse:
    """Return a streaming ``text/csv`` response with a UTF-8 BOM."""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", filename) or "export.csv"
    response = StreamingHttpResponse(
        csv_stream(header, rows),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    return response


# ---------------------------------------------------------------------------
# Small coercion helpers (shared by every spec)
# ---------------------------------------------------------------------------
def clean_text(
    value: Any,
    column: str,
    *,
    max_length: int | None = None,
) -> str:
    text = "" if value is None else str(value).strip()
    if max_length is not None and len(text) > max_length:
        raise CsvFieldError(
            column, f"Must be at most {max_length} characters."
        )
    return text


def parse_int(
    value: Any,
    column: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    default: int | None = None,
) -> int | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return default
    try:
        number = int(text)
    except (TypeError, ValueError) as exc:
        raise CsvFieldError(
            column, "Enter a whole number (no commas or decimals)."
        ) from exc
    if minimum is not None and number < minimum:
        raise CsvFieldError(column, f"Must be {minimum} or greater.")
    if maximum is not None and number > maximum:
        raise CsvFieldError(column, f"Must be {maximum} or less.")
    return number


def parse_decimal(
    value: Any,
    column: str,
    *,
    minimum: Decimal | None = None,
    default: Decimal | None = None,
) -> Decimal | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return default
    try:
        number = Decimal(text)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CsvFieldError(
            column, "Enter an amount like 12500.00 (no ৳ or commas)."
        ) from exc
    if not number.is_finite():
        raise CsvFieldError(column, "Enter a finite amount.")
    if minimum is not None and number < minimum:
        raise CsvFieldError(column, f"Must be {minimum} or greater.")
    return number


def parse_date(value: Any, column: str) -> date | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise CsvFieldError(column, "Use an ISO date, e.g. 2027-02-17.") from exc


def parse_bool(
    value: Any, column: str, *, default: bool | None = None
) -> bool | None:
    text = "" if value is None else str(value).strip().lower()
    if not text:
        return default
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    raise CsvFieldError(column, "Use True or False.")


def parse_enum(value: Any, column: str, enum) -> str | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    normalized = text.upper().replace(" ", "_").replace("-", "_")
    if normalized not in enum.values:
        raise CsvFieldError(
            column,
            f"'{text}' is not valid. Use one of: {', '.join(enum.values)}.",
        )
    return normalized


def parse_email(value: Any, column: str = "email") -> str:
    text = clean_text(value, column, max_length=254)
    if not text:
        return ""
    try:
        validate_email(text)
    except DjangoValidationError as exc:
        raise CsvFieldError(column, "Enter a valid email address.") from exc
    return text


def resolve_supplier(value: Any, column: str = "supplier") -> Supplier | None:
    """Resolve a supplier by natural key (name), or raise a cell error."""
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
# Live specs (W7): stock + suppliers
# ---------------------------------------------------------------------------
def _stock_label(row: dict) -> str:
    sku = str(row.get("sku", "") or "").strip()
    name = str(row.get("name", "") or "").strip()
    return f"{sku} — {name}".strip(" —")


def _coerce_stock(row: dict) -> dict:
    errors: list[CsvFieldError] = []
    data: dict[str, Any] = {
        "name": clean_text(row.get("name"), "name", max_length=200),
        "sku": clean_text(row.get("sku"), "sku", max_length=50),
    }

    if "quantity" in row:
        try:
            data["quantity"] = parse_int(
                row.get("quantity"), "quantity", minimum=0, default=0
            )
        except CsvFieldError as exc:
            errors.append(exc)

    if "reorder_level" in row:
        try:
            data["reorder_level"] = parse_int(
                row.get("reorder_level"),
                "reorder_level",
                minimum=0,
                default=10,
            )
        except CsvFieldError as exc:
            errors.append(exc)

    if "location" in row:
        try:
            data["location"] = clean_text(
                row.get("location"), "location", max_length=100
            )
        except CsvFieldError as exc:
            errors.append(exc)

    if "status" in row:
        try:
            status = parse_enum(row.get("status"), "status", StockStatus)
            if status:
                data["status"] = status
        except CsvFieldError as exc:
            errors.append(exc)

    if "supplier" in row:
        try:
            data["supplier"] = resolve_supplier(row.get("supplier"))
        except CsvFieldError as exc:
            errors.append(exc)

    if errors:
        raise CsvRowError(errors)
    return data


def _supplier_label(row: dict) -> str:
    return str(row.get("name", "") or "").strip()


def _coerce_supplier(row: dict) -> dict:
    errors: list[CsvFieldError] = []
    data: dict[str, Any] = {
        "name": clean_text(row.get("name"), "name", max_length=200),
    }

    text_fields = {
        "contact_person": 100,
        "phone": 20,
        "country": 60,
    }
    for name, max_length in text_fields.items():
        if name not in row:
            continue
        try:
            value = clean_text(row.get(name), name, max_length=max_length)
            if name == "country" and not value:
                value = "Bangladesh"
            data[name] = value
        except CsvFieldError as exc:
            errors.append(exc)

    if "email" in row:
        try:
            data["email"] = parse_email(row.get("email"))
        except CsvFieldError as exc:
            errors.append(exc)

    if "kind" in row:
        try:
            kind = parse_enum(row.get("kind"), "kind", SupplierKind)
            if kind:
                data["kind"] = kind
        except CsvFieldError as exc:
            errors.append(exc)

    if "is_active" in row:
        try:
            data["is_active"] = parse_bool(
                row.get("is_active"), "is_active", default=True
            )
        except CsvFieldError as exc:
            errors.append(exc)

    if errors:
        raise CsvRowError(errors)
    return data


STOCK_SPEC = ImportSpec(
    key="stock",
    label="Stock items",
    model=StockItem,
    required_columns=("name", "sku"),
    optional_columns=(
        "quantity",
        "reorder_level",
        "location",
        "status",
        "supplier",
    ),
    required_values=("name", "sku"),
    natural_key="sku",
    coerce=_coerce_stock,
    row_label=_stock_label,
    description=(
        "name,sku,quantity,reorder_level,location,status,supplier — "
        "supplier is matched by name."
    ),
)


SUPPLIER_SPEC = ImportSpec(
    key="suppliers",
    label="Suppliers",
    model=Supplier,
    required_columns=("name",),
    optional_columns=(
        "contact_person",
        "phone",
        "email",
        "country",
        "kind",
        "is_active",
    ),
    required_values=("name",),
    natural_key="name",
    coerce=_coerce_supplier,
    row_label=_supplier_label,
    description=(
        "name,contact_person,phone,email,country,kind,is_active — "
        "duplicate names update the existing supplier."
    ),
)


#: Locally-defined specs. ``core.importers`` owns the full five-module registry
#: (it imports these two and adds customers/pipeline/ledger).
IMPORT_SPECS: dict[str, ImportSpec | StubImportSpec] = {
    STOCK_SPEC.key: STOCK_SPEC,
    SUPPLIER_SPEC.key: SUPPLIER_SPEC,
}


def get_spec(key: str) -> ImportSpec | StubImportSpec | None:
    """Return the registered spec for a URL type key (full registry)."""
    from core.importers import get_spec as _get_spec

    return _get_spec(key)