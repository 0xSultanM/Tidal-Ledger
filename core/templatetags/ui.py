"""UI template filters shared by every app (02 §3.3, §8).

Enum-like strings are mapped with plain dicts on purpose: this module lands in
W2, before any domain model exists, and importing app models from a
templatetag would couple the design system to the schema wave.

Usage::

    {% load ui %}
    {{ invoice.total|taka }}          -> ৳ 12,500.00
    {{ ticket.created_at|dmy }}       -> 08/12/2026
    <span class="badge {{ ticket.status|badge_class }}">
    {{ ticket.status|dot_label }}     -> In Progress
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import template

register = template.Library()

# ---------------------------------------------------------------------------
# Money / dates
# ---------------------------------------------------------------------------
def taka(value):
    """Format a BDT amount as ``৳ 12,500.00``; never raise on bad input."""
    if value is None or value == "":
        amount = Decimal("0")
    else:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            amount = Decimal("0")
    if not amount.is_finite():
        amount = Decimal("0")
    amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"৳ {amount:,.2f}"


def dmy(value):
    """Format a date/datetime as ``DD/MM/YYYY``; blank for None/invalid."""
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return ""


# ---------------------------------------------------------------------------
# Badge colour map — 02 §3.3 (one table, all apps)
# ---------------------------------------------------------------------------
# Every enum value in the system that can appear as a status badge. Keys are
# upper-case; ``badge_class`` normalises spaces/hyphens to underscores so the
# human labels ("In Progress") also work when a non-model string slips in.
BADGE_CLASSES = {
    # TicketStatus
    "NEW": "badge--blue",
    "OPEN": "badge--blue",
    "IN_PROGRESS": "badge--teal",
    "WAITING_CUSTOMER": "badge--amber",
    "PENDING_CUSTOMER": "badge--amber",
    "RESOLVED": "badge--green",
    "CLOSED": "badge--gray",
    # OrderStatus (supply chain)
    "PENDING": "badge--gray",
    "DRAFT": "badge--gray",
    "PLACED": "badge--gray",
    "CONFIRMED": "badge--blue",
    "IN_TRANSIT": "badge--amber",
    "AT_CUSTOMS": "badge--amber",
    "DELIVERED": "badge--green",
    "CANCELLED": "badge--red",
    "DELAYED": "badge--red",
    # SalesStage
    "LEAD": "badge--gray",
    "NEW_LEAD": "badge--gray",
    "CONTACTED": "badge--blue",
    "QUALIFIED": "badge--teal",
    "PROPOSAL": "badge--amber",
    "PROPOSAL_SENT": "badge--amber",
    "NEGOTIATION": "badge--teal",
    "WON": "badge--green",
    "LOST": "badge--red",
    # StockStatus
    "IN_STOCK": "badge--green",
    "LOW_STOCK": "badge--amber",
    "OUT_OF_STOCK": "badge--red",
    "INCOMING": "badge--blue",
    "ON_ORDER": "badge--blue",
    "DISCONTINUED": "badge--gray",
    # Invoice / payment / aging
    "SENT": "badge--blue",
    "PAID": "badge--green",
    "OVERDUE": "badge--red",
    "VOID": "badge--gray",
    "UNPAID": "badge--amber",
    "PARTIAL": "badge--blue",
    # Campaign / automation
    "SCHEDULED": "badge--blue",
    "QUEUED": "badge--amber",
    "RUNNING": "badge--blue",
    "DONE": "badge--green",
    "FAILED": "badge--red",
    # Priority
    "LOW": "badge--gray",
    "MEDIUM": "badge--blue",
    "HIGH": "badge--amber",
    "URGENT": "badge--red",
}

FALLBACK_BADGE = "badge--gray"


def _normalise(value):
    return str(value).strip().upper().replace("-", "_").replace(" ", "_")


def badge_class(value):
    """Map an enum-like value (or human label) to a ``badge--*`` class."""
    if value is None or value == "":
        return FALLBACK_BADGE
    return BADGE_CLASSES.get(_normalise(value), FALLBACK_BADGE)


# Labels that should not be blindly title-cased (acronyms / small words).
DOT_LABELS = {
    "AT_CUSTOMS": "At Customs",
    "IN_TRANSIT": "In Transit",
    "IN_STOCK": "In Stock",
    "LOW_STOCK": "Low Stock",
    "OUT_OF_STOCK": "Out of Stock",
    "ON_ORDER": "On Order",
    "IN_PROGRESS": "In Progress",
    "WAITING_CUSTOMER": "Waiting Customer",
    "PENDING_CUSTOMER": "Pending Customer",
    "NEW_LEAD": "New Lead",
    "PROPOSAL_SENT": "Proposal Sent",
    "HR_FINANCE": "HR / Finance",
    "INCOMING": "Incoming",
    "SENT": "Sent",
    "PAID": "Paid",
    "OVERDUE": "Overdue",
    "UNPAID": "Unpaid",
    "PARTIAL": "Partial",
    "DRAFT": "Draft",
    "OPEN": "Open",
    "NEW": "New",
    "CLOSED": "Closed",
    "RESOLVED": "Resolved",
    "CANCELLED": "Cancelled",
    "DELIVERED": "Delivered",
    "CONFIRMED": "Confirmed",
    "PENDING": "Pending",
    "PLACED": "Placed",
    "DELAYED": "Delayed",
    "LEAD": "Lead",
    "CONTACTED": "Contacted",
    "QUALIFIED": "Qualified",
    "PROPOSAL": "Proposal",
    "NEGOTIATION": "Negotiation",
    "WON": "Won",
    "LOST": "Lost",
    "DISCONTINUED": "Discontinued",
    "SCHEDULED": "Scheduled",
    "QUEUED": "Queued",
    "RUNNING": "Running",
    "DONE": "Done",
    "FAILED": "Failed",
    "VOID": "Void",
    "LOW": "Low",
    "MEDIUM": "Medium",
    "HIGH": "High",
    "URGENT": "Urgent",
}


def dot_label(value):
    """Return the human badge label: ``IN_PROGRESS`` -> ``In Progress``."""
    if value is None or value == "":
        return ""
    key = _normalise(value)
    if key in DOT_LABELS:
        return DOT_LABELS[key]
    return " ".join(part.capitalize() for part in key.split("_"))


# ---------------------------------------------------------------------------
# Generic object lookup for ``_table.html`` (works for dicts and model rows)
# ---------------------------------------------------------------------------
@register.simple_tag
def field_control(field):
    """Render a form widget with the component classes + ARIA wiring.

    ``_field.html`` cannot add attributes to ``{{ field }}`` directly, so this
    tag owns the ``aria-describedby`` / ``aria-invalid`` contract.
    """
    described_by = []
    attrs = {"class": "field__input"}
    if field.help_text:
        described_by.append(f"{field.auto_id}_helptext")
    if field.errors:
        described_by.append(f"{field.auto_id}_error")
        attrs["aria-invalid"] = "true"
    if described_by:
        attrs["aria-describedby"] = " ".join(described_by)
    return field.as_widget(attrs=attrs)


@register.filter
def ui_attr(obj, key):
    """Resolve ``row[key]`` or ``row.key`` without raising."""
    if obj is None:
        return ""
    if isinstance(obj, dict):
        return obj.get(key, "")
    return getattr(obj, key, "")


register.filter("taka", taka)
register.filter("dmy", dmy)
register.filter("badge_class", badge_class)
register.filter("dot_label", dot_label)