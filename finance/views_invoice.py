"""Invoice screens (WP-2.7 — H7/H8/H9).

Thin views (03 §2.2): creation always goes through
``finance.services.create_invoice()`` and issuing through
``finance.services.issue_invoice()``; the only direct write here is the VOID
status flip, because voiding has no ledger side effect. Everything
money-related stays ``Decimal`` in the service layer.

Routes live in ``finance/urls_invoice.py`` (names unchanged since W1); styles in
``static/css/apps/invoice.css`` (WP-2.6 owns ``finance.css`` this wave).
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import redirect, render

from accounts.models import Role
from core.mixins import role_required
from finance.forms_invoice import InvoiceForm, InvoiceLineFormSet
from finance.models import Invoice, InvoiceStatus, Receivable
from finance.services import create_invoice, issue_invoice

ZERO = Decimal("0.00")
PAGE_SIZE = 20
_FINANCE_ROLES = (Role.MANAGER, Role.HR_FINANCE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _filtered_invoices(request):
    """Apply the status + search filters from the query string."""
    invoices = Invoice.objects.select_related("customer")

    status = request.GET.get("status", "").strip().upper()
    if status in InvoiceStatus.values:
        invoices = invoices.filter(status=status)
    else:
        status = ""

    query = request.GET.get("q", "").strip()
    if query:
        invoices = invoices.filter(
            Q(number__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(customer__company__icontains=query)
        )
    return invoices, status, query


def _status_summary(selected):
    """Count + grand total per status, in enum order (H7 summary strip)."""
    rows = (
        Invoice.objects.values("status")
        .annotate(count=Count("id"), subtotal=Sum("subtotal"), tax=Sum("tax"))
        .order_by()
    )
    buckets = {row["status"]: row for row in rows}
    summary = []
    for value, label in InvoiceStatus.choices:
        row = buckets.get(value)
        total = ZERO
        if row:
            total = (row["subtotal"] or ZERO) + (row["tax"] or ZERO)
        summary.append(
            {
                "value": value,
                "label": label,
                "count": row["count"] if row else 0,
                "total": total,
                "active": value == selected,
            }
        )
    return summary


def _filtered_total(invoices):
    totals = invoices.aggregate(
        count=Count("id"), subtotal=Sum("subtotal"), tax=Sum("tax")
    )
    subtotal = totals["subtotal"] or ZERO
    tax = totals["tax"] or ZERO
    return {
        "count": totals["count"] or 0,
        "subtotal": subtotal,
        "tax": tax,
        "total": subtotal + tax,
    }


def _querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


def _missing_invoice(request):
    """A stale/deleted link returns to the list instead of a bare 404."""
    messages.error(request, "That invoice no longer exists.")
    return redirect("finance:invoice_list")


# ---------------------------------------------------------------------------
# H7 — Invoice list
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def invoice_list(request):
    invoices, status, query = _filtered_invoices(request)
    totals = _filtered_total(invoices)

    paginator = Paginator(invoices, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "finance/invoice/list.html",
        {
            "page_title": "Invoices",
            "invoices": page_obj.object_list,
            "page_obj": page_obj,
            "summary": _status_summary(status),
            "selected_status": status,
            "query": query,
            "totals": totals,
            "querystring": _querystring_without_page(request),
        },
    )


# ---------------------------------------------------------------------------
# H8 — Create invoice (line-item formset + live totals)
# ---------------------------------------------------------------------------


def _lines_from_formset(formset):
    """Collect cleaned, non-deleted line rows for ``create_invoice()``."""
    lines = []
    for form in formset.forms:
        data = form.cleaned_data
        if not data or data.get("DELETE"):
            continue
        if not data.get("description"):
            continue
        lines.append(
            {
                "stock_item": data.get("stock_item"),
                "description": data["description"],
                "quantity": data.get("quantity") or 0,
                "unit_price": data.get("unit_price"),
            }
        )
    return lines


@role_required(*_FINANCE_ROLES)
def invoice_create(request):
    if request.method == "POST":
        form = InvoiceForm(request.POST)
        formset = InvoiceLineFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            lines = _lines_from_formset(formset)
            try:
                invoice = create_invoice(
                    form.cleaned_data["customer"],
                    lines,
                    tax=form.cleaned_data["tax"],
                    issued_on=form.cleaned_data["issued_on"],
                    due_on=form.cleaned_data["due_on"],
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(
                    request, f"Invoice {invoice.number} saved as a draft."
                )
                return redirect("finance:invoice_detail", pk=invoice.pk)
    else:
        form = InvoiceForm()
        formset = InvoiceLineFormSet()

    return render(
        request,
        "finance/invoice/form.html",
        {
            "page_title": "New invoice",
            "form": form,
            "formset": formset,
        },
    )


# ---------------------------------------------------------------------------
# H9 — Invoice detail
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def invoice_detail(request, pk):
    invoice = (
        Invoice.objects.select_related("customer").filter(pk=pk).first()
    )
    if invoice is None:
        return _missing_invoice(request)
    lines = invoice.lines.select_related("stock_item").order_by("id")
    receivable = (
        Receivable.objects.filter(
            customer=invoice.customer,
            due_date=invoice.due_on,
            amount=invoice.total,
        )
        .order_by("id")
        .first()
    )
    return render(
        request,
        "finance/invoice/detail.html",
        {
            "page_title": f"Invoice {invoice.number}",
            "invoice": invoice,
            "lines": lines,
            "receivable": receivable,
            "can_send": invoice.status == InvoiceStatus.DRAFT,
            "can_void": invoice.status
            not in {InvoiceStatus.PAID, InvoiceStatus.VOID},
            "is_void": invoice.status == InvoiceStatus.VOID,
            "is_paid": invoice.status == InvoiceStatus.PAID,
        },
    )


# ---------------------------------------------------------------------------
# Actions — send (issue) + void
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def invoice_send(request, pk):
    """Issue a draft: status → SENT + exactly one Receivable (service-guarded).

    GET is a safe redirect back to the detail page so the URL stays
    introspectable by the route-matrix harness; only POST mutates.
    """
    invoice = Invoice.objects.filter(pk=pk).first()
    if invoice is None:
        return _missing_invoice(request)
    if request.method != "POST":
        return redirect("finance:invoice_detail", pk=invoice.pk)

    try:
        issue_invoice(invoice.pk, user=request.user)
    except ValidationError as exc:
        detail = exc.messages[0] if exc.messages else "Invoice cannot be issued."
        messages.error(request, detail)
    else:
        messages.success(
            request,
            f"Invoice {invoice.number} sent. A receivable is now on the books.",
        )
    return redirect("finance:invoice_detail", pk=invoice.pk)


@role_required(*_FINANCE_ROLES)
def invoice_void(request, pk):
    """Void a draft/sent invoice. PAID and VOID invoices are locked."""
    invoice = Invoice.objects.filter(pk=pk).first()
    if invoice is None:
        return _missing_invoice(request)
    if request.method != "POST":
        return redirect("finance:invoice_detail", pk=invoice.pk)

    if invoice.status == InvoiceStatus.PAID:
        messages.error(
            request, "A paid invoice cannot be voided — it is already settled."
        )
    elif invoice.status == InvoiceStatus.VOID:
        messages.info(request, "This invoice is already void.")
    else:
        invoice.status = InvoiceStatus.VOID
        invoice.save(update_fields=["status", "updated_at"])
        messages.success(request, f"Invoice {invoice.number} voided.")
    return redirect("finance:invoice_detail", pk=invoice.pk)


# ---------------------------------------------------------------------------
# Print — standalone A4 sheet (01 §2.10)
# ---------------------------------------------------------------------------


@role_required(*_FINANCE_ROLES)
def invoice_print(request, pk):
    invoice = (
        Invoice.objects.select_related("customer").filter(pk=pk).first()
    )
    if invoice is None:
        return _missing_invoice(request)
    lines = list(invoice.lines.select_related("stock_item").order_by("id"))
    return render(
        request,
        "finance/invoice/print.html",
        {
            "page_title": f"Invoice {invoice.number}",
            "invoice": invoice,
            "lines": lines,
        },
    )