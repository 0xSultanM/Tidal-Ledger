"""Core page views that are not owned by a feature module.

WP-0.3 adds the living styleguide. Auth mixins arrive in WP-0.7, so the
role check here is deliberately small: authenticated non-managers get 403,
anonymous visitors are redirected to the login page with ``?next=``.
"""

from datetime import date
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import render

# ---------------------------------------------------------------------------
# Styleguide-only sample form (no model, no save)
# ---------------------------------------------------------------------------
class StyleguideForm(forms.Form):
    customer = forms.CharField(
        label="Customer name",
        max_length=80,
        help_text="Legal name as it appears on the invoice.",
    )
    amount = forms.DecimalField(
        label="Amount (BDT)",
        max_digits=12,
        decimal_places=2,
        help_text="Use the full amount including tax.",
    )
    due_date = forms.DateField(
        label="Due date",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Dates display as DD/MM/YYYY across the app.",
    )
    email = forms.EmailField(
        label="Email",
        help_text="The receipt is sent to this address.",
        error_messages={"invalid": "Enter a valid email address."},
    )
    notes = forms.CharField(
        label="Internal notes",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Only visible to staff.",
    )


def _badge_groups():
    return [
        {
            "name": "TicketStatus",
            "values": [
                ("NEW", "New"),
                ("OPEN", "Open"),
                ("IN_PROGRESS", "In Progress"),
                ("WAITING_CUSTOMER", "Waiting Customer"),
                ("RESOLVED", "Resolved"),
                ("CLOSED", "Closed"),
            ],
        },
        {
            "name": "OrderStatus (supply)",
            "values": [
                ("DRAFT", "Draft"),
                ("PLACED", "Placed / Pending"),
                ("IN_TRANSIT", "In Transit"),
                ("AT_CUSTOMS", "At Customs"),
                ("DELIVERED", "Delivered"),
                ("CANCELLED", "Cancelled / Delayed"),
            ],
        },
        {
            "name": "SalesStage (pipeline)",
            "values": [
                ("NEW_LEAD", "Lead"),
                ("CONTACTED", "Contacted"),
                ("QUALIFIED", "Qualified"),
                ("PROPOSAL_SENT", "Proposal"),
                ("NEGOTIATION", "Negotiation"),
                ("WON", "Won"),
                ("LOST", "Lost"),
            ],
        },
        {
            "name": "StockStatus",
            "values": [
                ("IN_STOCK", "In Stock"),
                ("LOW_STOCK", "Low Stock"),
                ("OUT_OF_STOCK", "Out of Stock"),
                ("INCOMING", "On Order / Incoming"),
                ("DISCONTINUED", "Discontinued"),
            ],
        },
        {
            "name": "InvoiceStatus",
            "values": [
                ("DRAFT", "Draft"),
                ("SENT", "Sent"),
                ("PAID", "Paid"),
                ("OVERDUE", "Overdue"),
                ("VOID", "Void"),
            ],
        },
        {
            "name": "PayStatus / aging",
            "values": [
                ("UNPAID", "Unpaid"),
                ("PARTIAL", "Partially paid"),
                ("PAID", "Paid"),
                ("OVERDUE", "Overdue"),
            ],
        },
        {
            "name": "CampaignStatus",
            "values": [
                ("DRAFT", "Draft"),
                ("SCHEDULED", "Scheduled"),
                ("QUEUED", "Queued"),
                ("SENT", "Sent"),
            ],
        },
        {
            "name": "Priority",
            "values": [
                ("LOW", "Low"),
                ("MEDIUM", "Medium"),
                ("HIGH", "High"),
                ("URGENT", "Urgent"),
            ],
        },
    ]


def _table_columns():
    return [
        {"label": "Item", "key": "item", "type": "primary"},
        {"label": "Status", "key": "status", "type": "badge"},
        {"label": "Qty", "key": "quantity", "type": "numeric"},
        {"label": "Stock value", "key": "value", "type": "taka"},
        {"label": "Updated", "key": "updated", "type": "date"},
    ]


def _table_rows():
    return [
        {
            "item": "Cotton Panjabi — Navy",
            "status": "IN_STOCK",
            "quantity": 148,
            "value": Decimal("222000.00"),
            "updated": date(2026, 12, 8),
        },
        {
            "item": "Jamdani Saree — Red",
            "status": "LOW_STOCK",
            "quantity": 7,
            "value": Decimal("59500.00"),
            "updated": date(2026, 12, 7),
        },
        {
            "item": "Leather Sandal — Brown",
            "status": "OUT_OF_STOCK",
            "quantity": 0,
            "value": Decimal("0.00"),
            "updated": date(2026, 12, 5),
        },
        {
            "item": "Winter Shawl — Charcoal",
            "status": "INCOMING",
            "quantity": 0,
            "value": Decimal("84000.00"),
            "updated": date(2026, 12, 3),
        },
    ]


def _festival_weeks():
    """December 2026 calendar grid (Mon-first), with sample festival chips."""
    festivals = {16: ["Victory Day"], 31: ["Winter season"]}
    weeks = []
    week = [None] * 7  # Dec 1 2026 is a Tuesday
    for day in range(1, 32):
        weekday = day % 7  # 0 = Monday; Dec 1 = Tuesday (1)
        if weekday == 0 and any(week):
            weeks.append(week)
            week = [None] * 7
        week[weekday] = {
            "day": day,
            "is_today": day == 8,
            "festivals": festivals.get(day, []),
        }
    weeks.append(week)
    return weeks


def _pipeline_stages():
    return [
        {
            "key": "NEW_LEAD",
            "label": "Lead",
            "count": 2,
            "total": Decimal("185000.00"),
            "cards": [
                {
                    "title": "Rahman Fabrics",
                    "customer": "Rahman Traders",
                    "amount": Decimal("95000.00"),
                    "close_date": date(2026, 12, 20),
                    "overdue": False,
                    "url": "#",
                },
                {
                    "title": "Chattogram Retail",
                    "customer": "Nasir Ahmed",
                    "amount": Decimal("90000.00"),
                    "close_date": date(2026, 12, 28),
                    "overdue": False,
                    "url": "#",
                },
            ],
        },
        {
            "key": "CONTACTED",
            "label": "Contacted",
            "count": 1,
            "total": Decimal("220000.00"),
            "cards": [
                {
                    "title": "Dhaka Wholesale",
                    "customer": "Farhana Islam",
                    "amount": Decimal("220000.00"),
                    "close_date": date(2026, 12, 10),
                    "overdue": False,
                    "url": "#",
                }
            ],
        },
        {
            "key": "QUALIFIED",
            "label": "Qualified",
            "count": 1,
            "total": Decimal("450000.00"),
            "cards": [
                {
                    "title": "Eid Collection — Sylhet",
                    "customer": "Sylhet Style House",
                    "amount": Decimal("450000.00"),
                    "close_date": date(2026, 12, 15),
                    "overdue": True,
                    "url": "#",
                }
            ],
        },
        {
            "key": "PROPOSAL_SENT",
            "label": "Proposal",
            "count": 1,
            "total": Decimal("310000.00"),
            "cards": [
                {
                    "title": "Winter Uniform Order",
                    "customer": "Meghna Mills",
                    "amount": Decimal("310000.00"),
                    "close_date": date(2026, 12, 22),
                    "overdue": False,
                    "url": "#",
                }
            ],
        },
        {
            "key": "WON",
            "label": "Won",
            "count": 1,
            "total": Decimal("128500.00"),
            "cards": [
                {
                    "title": "Corporate Gifting",
                    "customer": "BRAC Bank",
                    "amount": Decimal("128500.00"),
                    "close_date": date(2026, 12, 4),
                    "overdue": False,
                    "url": "#",
                }
            ],
        },
        {
            "key": "LOST",
            "label": "Lost",
            "count": 0,
            "total": Decimal("0.00"),
            "cards": [],
        },
    ]


def _styleguide_context():
    demo_form = StyleguideForm(initial={"due_date": date(2026, 12, 31)})
    error_form = StyleguideForm(
        data={
            "customer": "",
            "amount": "abc",
            "due_date": "",
            "email": "not-an-email",
            "notes": "",
        },
        auto_id="err_%s",
    )
    paginator = Paginator([f"row-{i}" for i in range(1, 54)], 10)
    return {
        "badge_groups": _badge_groups(),
        "table_columns": _table_columns(),
        "table_rows": _table_rows(),
        "demo_form": demo_form,
        "error_form": error_form,
        "page_obj": paginator.page(2),
        "querystring": "q=panjabi",
        "chart_columns": [
            {"label": "Month", "key": "month", "type": "primary"},
            {"label": "Sales", "key": "sales", "type": "taka"},
        ],
        "chart_rows": [
            {"month": "November", "sales": Decimal("845000.00")},
            {"month": "December", "sales": Decimal("932500.00")},
        ],
        "thread_messages": [
            {
                "kind": "customer",
                "author": "Rahim Uddin",
                "initials": "RU",
                "source": "WhatsApp",
                "when": "08/12 · 10:12",
                "body": "Assalamu alaikum, my Panjabi order arrived with a torn sleeve. Can you replace it?",
            },
            {
                "kind": "staff",
                "author": "Nusrat Jahan",
                "initials": "NJ",
                "when": "08/12 · 10:18",
                "body": "Walaikum assalam, Rahim bhai. Sorry about that — I can arrange a replacement today. Could you send a photo?",
            },
            {
                "kind": "system",
                "body": "Status changed Open → In Progress by Nusrat Jahan",
            },
            {
                "kind": "note",
                "author": "Nusrat Jahan",
                "initials": "NJ",
                "when": "08/12 · 10:20",
                "body": "Checked with warehouse: two replacements in stock.",
            },
            {
                "kind": "customer",
                "author": "Rahim Uddin",
                "initials": "RU",
                "source": "WhatsApp",
                "when": "08/12 · 10:22",
                "body": "Sent the photo. Thank you!",
            },
        ],
        "pipeline_stages": _pipeline_stages(),
        "festival_weeks": _festival_weeks(),
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "festival_events": [
            {
                "name": "Eid-ul-Adha",
                "date": date(2026, 12, 29),
                "days_until": 21,
                "greeting": "Eid Mubarak",
                "create_url": "#",
            },
            {
                "name": "Pohela Falgun",
                "date": date(2027, 2, 13),
                "days_until": 67,
                "greeting": "Shuvo Pohela Falgun",
                "create_url": "#",
            },
            {
                "name": "Pohela Boishakh",
                "date": date(2027, 4, 14),
                "days_until": 127,
                "greeting": "Shubho Noboborsho",
                "create_url": "#",
            },
        ],
        "filter_chips": [
            {"label": "Low stock", "active": True, "url": "#", "remove_url": "#"},
            {"label": "Dhaka warehouse", "active": False, "url": "#"},
            {"label": "Imported", "active": False, "url": "#"},
        ],
        "nav_items": [
            ("Dashboard", True),
            ("Inventory", False),
            ("Supply chain", False),
            ("Finance", False),
            ("Reports", False),
        ],
    }


def styleguide(request):
    """Living component library (02 §4) at ``/styleguide/``."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if request.user.role != "MANAGER":
        return HttpResponseForbidden("The styleguide is available to managers only.")
    return render(request, "styleguide.html", _styleguide_context())


@login_required
def search(request):
    """Global jump-to-record stub — real search lands in M4.

    The topbar form posts here today so the control is honest (it never points
    at ``#``); the template renders the shared empty-state component.
    """
    query = (request.GET.get("q") or "").strip()
    return render(request, "core/search.html", {"query": query})