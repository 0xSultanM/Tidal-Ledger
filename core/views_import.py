"""G5 — shared CSV import screen (upload → dry-run → confirm).

The view is deliberately generic: everything model-specific lives in the
:mod:`core.csvio` registry.  Parsed rows are kept in the session under a
one-time token (bounded to three pending previews, 2 MB upload cap), so a
confirm or cancel request can never smuggle in different data than the
review page showed.

Routes (``core/urls_import.py``)::

    /import/<type>/                     GET upload / review / done
    /import/<type>/  POST action=upload parse + dry-run → review redirect
    /import/<type>/  POST action=confirm commit valid rows in one transaction
    /import/<type>/  POST action=cancel  discard the preview, commit nothing
"""

from __future__ import annotations

import json
import secrets
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse

from core.csvio import (
    MAX_PENDING_IMPORTS,
    MAX_ROWS,
    MAX_UPLOAD_BYTES,
    CsvImportError,
    CsvRow,
    StubImportSpec,
    commit_rows,
    read_csv,
    validate_headers,
    validate_rows,
)
from core.importers import get_spec

PENDING_SESSION_KEY = "core.csv_import.pending"
RESULT_SESSION_KEY = "core.csv_import.result"

ACTIONS = {"upload", "confirm", "cancel"}


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------
def _pending_map(request) -> dict:
    value = request.session.get(PENDING_SESSION_KEY, {})
    return dict(value) if isinstance(value, dict) else {}


def _get_pending(request, token: str) -> dict | None:
    if not token:
        return None
    payload = _pending_map(request).get(token)
    return payload if isinstance(payload, dict) else None


def _drop_pending(request, token: str | None = None) -> None:
    pending = _pending_map(request)
    if token is None:
        pending.clear()
    else:
        pending.pop(token, None)
    request.session[PENDING_SESSION_KEY] = pending
    request.session.modified = True


def _store_pending(request, spec, headers, rows) -> str:
    pending = _pending_map(request)
    token = secrets.token_urlsafe(16)
    payload = {
        "type": spec.key,
        "headers": list(headers),
        "row_count": len(rows),
        "rows": [
            {"number": row.number, "values": dict(row)} for row in rows
        ],
    }

    # The upload cap already bounds this, but JSON escaping can inflate a
    # spreadsheet-sized payload; keep the session copy under the same cap.
    if len(json.dumps(payload, ensure_ascii=False)) > MAX_UPLOAD_BYTES:
        raise CsvImportError(
            "The preview is too large to keep in the session. "
            "Split the file into smaller imports."
        )

    pending[token] = payload
    while len(pending) > MAX_PENDING_IMPORTS:
        pending.pop(next(iter(pending)))
    request.session[PENDING_SESSION_KEY] = pending
    request.session.modified = True
    return token


def _rows_from_payload(payload: dict) -> list[CsvRow]:
    rows: list[CsvRow] = []
    for item in payload.get("rows", []):
        if not isinstance(item, dict):
            continue
        values = item.get("values")
        if not isinstance(values, dict):
            continue
        rows.append(
            CsvRow(values, number=int(item.get("number", 0) or 0))
        )
    return rows


# ---------------------------------------------------------------------------
# URL/render helpers
# ---------------------------------------------------------------------------
def _import_url(spec, **params) -> str:
    base = reverse("core:import_type", kwargs={"type_key": spec.key})
    query = urlencode({key: value for key, value in params.items() if value})
    return f"{base}?{query}" if query else base


def _upload_context(spec, **extra) -> dict:
    context = {
        "spec": spec,
        "columns": list(spec.columns) if hasattr(spec, "columns") else [],
        "max_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
        "max_rows": MAX_ROWS,
        "file_errors": [],
        "cancelled": False,
        "unavailable": isinstance(spec, StubImportSpec),
    }
    context.update(extra)
    return context


def _review_rows(results) -> list[dict]:
    rows = []
    for result in results:
        rows.append(
            {
                "number": result.number,
                "label": result.label,
                "action": result.action,
                "ok": result.is_valid,
                "errors": [
                    {"column": error.column, "message": error.message}
                    for error in result.errors
                ],
            }
        )
    return rows


def _render_review(request, spec, token: str, payload: dict, results):
    valid_count = sum(1 for result in results if result.committable)
    error_count = len(results) - sum(1 for result in results if result.is_valid)
    return render(
        request,
        "core/import_review.html",
        {
            "spec": spec,
            "token": token,
            "results": _review_rows(results),
            "total_count": len(results),
            "valid_count": valid_count,
            "invalid_count": error_count,
            "update_count": sum(1 for r in results if r.exists and r.is_valid),
            "headers": payload.get("headers", []),
        },
    )


# ---------------------------------------------------------------------------
# View
# ---------------------------------------------------------------------------
@login_required
def import_type(request, type_key: str):
    """One URL for the whole G5 flow; ``action`` selects the step."""
    spec = get_spec(type_key)
    if spec is None:
        raise Http404(f"Unknown import type: {type_key}")

    if isinstance(spec, StubImportSpec) or not spec.available:
        if request.method == "POST":
            raise Http404(f"Import type '{spec.key}' is not available yet.")
        return render(
            request,
            "core/import_upload.html",
            _upload_context(spec, unavailable_message=spec.message),
        )

    if request.method == "POST":
        action = request.POST.get("action", "upload")
        if action not in ACTIONS:
            return HttpResponseBadRequest("Unknown import action.")

        if action == "cancel":
            token = request.POST.get("token", "")
            _drop_pending(request, token)
            messages.info(request, "Import cancelled. Nothing was saved.")
            return redirect(_import_url(spec, cancelled="1"))

        if action == "confirm":
            token = request.POST.get("token", "")
            payload = _get_pending(request, token)
            if payload is None:
                messages.error(
                    request,
                    "That preview has expired. Upload the file again.",
                )
                return redirect(_import_url(spec))

            rows = _rows_from_payload(payload)
            results = validate_rows(spec, rows)
            commit = commit_rows(spec, results, dry_run_state=payload)
            if not commit.ok:
                messages.error(request, commit.error)
                return redirect(_import_url(spec, token=token))

            _drop_pending(request, token)
            request.session[RESULT_SESSION_KEY] = {
                "key": spec.key,
                "label": spec.label,
                "created": commit.created,
                "updated": commit.updated,
                "skipped": commit.skipped,
                "total": commit.total,
            }
            request.session.modified = True
            return redirect(_import_url(spec, done="1"))

        # action == "upload": parse, validate the header, store the preview.
        upload = request.FILES.get("file")
        if upload is None:
            return render(
                request,
                "core/import_upload.html",
                _upload_context(
                    spec,
                    file_errors=["Choose a CSV file to upload."],
                ),
            )

        try:
            headers, rows, _encoding = read_csv(upload)
        except CsvImportError as exc:
            return render(
                request,
                "core/import_upload.html",
                _upload_context(spec, file_errors=[str(exc)]),
            )

        header_errors = validate_headers(spec, headers)
        if header_errors:
            return render(
                request,
                "core/import_upload.html",
                _upload_context(spec, file_errors=header_errors),
            )

        try:
            token = _store_pending(request, spec, headers, rows)
        except CsvImportError as exc:
            return render(
                request,
                "core/import_upload.html",
                _upload_context(spec, file_errors=[str(exc)]),
            )
        return redirect(_import_url(spec, token=token))

    # GET -----------------------------------------------------------------
    token = request.GET.get("token", "")
    if token:
        payload = _get_pending(request, token)
        if payload is None or payload.get("type") != spec.key:
            messages.error(
                request, "That preview has expired. Upload the file again."
            )
            return redirect(_import_url(spec))

        rows = _rows_from_payload(payload)
        results = validate_rows(spec, rows)
        return _render_review(request, spec, token, payload, results)

    if request.GET.get("done"):
        summary = request.session.pop(RESULT_SESSION_KEY, None)
        if not summary or summary.get("key") != spec.key:
            return redirect(_import_url(spec))
        return render(
            request,
            "core/import_done.html",
            {"spec": spec, "summary": summary},
        )

    return render(
        request,
        "core/import_upload.html",
        _upload_context(
            spec,
            cancelled=bool(request.GET.get("cancelled")),
        ),
    )