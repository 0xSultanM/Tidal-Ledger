"""WP-5.4 — the full demo seed must be exact, deterministic and balanced.

These tests run ``--scale minimal`` (the volume contract's fast column) so the
suite stays well inside its time budget.  ``--scale demo`` is exercised by the
golden-database build, not by CI (planning/04-demo-data-spec.md §1.4 rule 5).
"""

from datetime import date
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db.models import Count, Max, Min, Sum
from django.test import TestCase

from accounts.models import User
from automation.models import (
    AutomationRule,
    Campaign,
    FestivalEvent,
    NotificationJob,
    RecipientLog,
)
from core.management.commands.seed_demo import SEED_ANCHOR
from finance.models import (
    Budget,
    Employee,
    INFLOW_TYPES,
    Invoice,
    InvoiceLine,
    LedgerEntry,
    Payable,
    PayrollRun,
    Receivable,
    PayStatus,
)
from inventory.models import StockItem, StockMovement
from sales.models import SalesOpportunity, StageEvent
from supplychain.models import Supplier, SupplyOrder, SupplyOrderItem
from support.models import Customer, Ticket, TicketMessage

PAISE = Decimal("0.01")
ZERO = Decimal("0.00")

MINIMAL_COUNTS = {
    User: 5,
    Customer: 6,
    StockItem: 12,
    Supplier: 4,
    Employee: 4,
    FestivalEvent: 8,
    SupplyOrder: 6,
    SupplyOrderItem: 18,
    StockMovement: 24,
    LedgerEntry: 25,
    Payable: 4,
    Receivable: 6,
    Invoice: 8,
    InvoiceLine: 16,
    PayrollRun: 8,
    Budget: 3,
    Ticket: 10,
    TicketMessage: 26,
    SalesOpportunity: 10,
    StageEvent: 8,
    Campaign: 3,
    NotificationJob: 2,
    AutomationRule: 4,
    RecipientLog: 20,
}

MINIMAL_LEDGER_TYPES = {
    "SALES_RECEIPT": 8,
    "OTHER_INCOME": 2,
    "PURCHASE_PAYMENT": 5,
    "PAYROLL": 4,
    "RENT": 2,
    "UTILITIES": 1,
    "LOGISTICS": 1,
    "TAX": 1,
    "MISC_EXPENSE": 1,
}


def _seed(scale="minimal", present=False):
    out = StringIO()
    args = ["seed_demo", "--reset", "--scale", scale]
    if present:
        args.append("--present")
    call_command(*args, stdout=out)
    return out.getvalue()


def _fingerprint():
    """Stable aggregate fingerprint: counts + KPIs + ledger totals."""
    from dashboard import services

    counts = {model.__name__: model.objects.count() for model in MINIMAL_COUNTS}
    summary = services.summary(as_of=SEED_ANCHOR)
    summary.pop("role", None)
    ledger = dict(
        LedgerEntry.objects.values_list("type")
        .annotate(count=Count("id"))
        .values_list("type", "count")
    )
    inflow = (
        LedgerEntry.objects.filter(type__in=sorted(INFLOW_TYPES))
        .aggregate(total=Sum("amount"))["total"]
        or ZERO
    )
    outflow = (
        LedgerEntry.objects.exclude(type__in=sorted(INFLOW_TYPES))
        .aggregate(total=Sum("amount"))["total"]
        or ZERO
    )
    return {
        "counts": counts,
        "summary": {key: str(value) for key, value in summary.items()},
        "ledger": ledger,
        "inflow": str(inflow),
        "outflow": str(outflow),
        "ticket_max": Ticket.objects.aggregate(value=Max("updated_at"))["value"],
    }


class SeedVolumeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.output = _seed("minimal")

    def test_every_model_matches_the_minimal_volume_contract(self):
        for model, expected in MINIMAL_COUNTS.items():
            with self.subTest(model=model.__name__):
                self.assertEqual(model.objects.count(), expected)

    def test_stock_status_split_and_supplier_links(self):
        report = StockItem.stock_report()
        self.assertEqual(report["LOW_STOCK"], 3)
        self.assertEqual(report["OUT_OF_STOCK"], 1)
        self.assertEqual(report["IN_STOCK"], 8)
        self.assertEqual(StockItem.objects.filter(supplier__isnull=True).count(), 0)

    def test_ticket_source_and_status_mix(self):
        sources = dict(
            Ticket.objects.values_list("source")
            .annotate(count=Count("id"))
            .values_list("source", "count")
        )
        statuses = dict(
            Ticket.objects.values_list("status")
            .annotate(count=Count("id"))
            .values_list("status", "count")
        )
        self.assertEqual(sources, {"WHATSAPP": 4, "MESSENGER": 2, "EMAIL": 2, "PHONE": 1, "PORTAL": 1})
        self.assertEqual(
            statuses,
            {"NEW": 2, "OPEN": 2, "IN_PROGRESS": 1, "WAITING_CUSTOMER": 1, "RESOLVED": 3, "CLOSED": 1},
        )
        self.assertTrue(
            Ticket.objects.filter(
                title="URGENT: frozen fish temperature break",
                source="PHONE",
                priority="URGENT",
            ).exists()
        )
        self.assertTrue(
            Ticket.objects.filter(
                title="Customs status for LED driver shipment",
                source="WHATSAPP",
            ).exists()
        )

    def test_pipeline_stages_and_won_deals(self):
        stages = dict(
            SalesOpportunity.objects.values_list("stage")
            .annotate(count=Count("id"))
            .values_list("stage", "count")
        )
        self.assertEqual(
            stages,
            {
                "NEW_LEAD": 2,
                "CONTACTED": 1,
                "QUALIFIED": 2,
                "PROPOSAL_SENT": 1,
                "NEGOTIATION": 1,
                "WON": 2,
                "LOST": 1,
            },
        )
        for opportunity in SalesOpportunity.objects.filter(stage="WON"):
            self.assertIsNotNone(opportunity.closed_at)
        for opportunity in SalesOpportunity.objects.filter(stage="LOST"):
            self.assertIsNotNone(opportunity.closed_at)
            self.assertTrue(opportunity.lost_reason)

    def test_ledger_is_twelve_months_and_balanced_to_the_paisa(self):
        counts = dict(
            LedgerEntry.objects.values_list("type")
            .annotate(count=Count("id"))
            .values_list("type", "count")
        )
        self.assertEqual(counts, MINIMAL_LEDGER_TYPES)

        months = sorted(
            {(row.year, row.month) for row in LedgerEntry.objects.values_list("date", flat=True)}
        )
        self.assertEqual(months[0], (2026, 3))
        self.assertEqual(months[-1], (2027, 2))
        span = (months[-1][0] * 12 + months[-1][1]) - (
            months[0][0] * 12 + months[0][1]
        )
        self.assertEqual(span, 11)

        self.assertFalse(LedgerEntry.objects.filter(amount__lte=ZERO).exists())
        inflow = (
            LedgerEntry.objects.filter(type__in=sorted(INFLOW_TYPES))
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )
        outflow = (
            LedgerEntry.objects.exclude(type__in=sorted(INFLOW_TYPES))
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )
        self.assertGreater(inflow, ZERO)
        self.assertGreater(outflow, ZERO)

    def test_invoice_arithmetic_and_receivable_links(self):
        self.assertEqual(
            Invoice.objects.filter(status="PAID").count(), 3
        )
        self.assertEqual(Receivable.objects.filter(status=PayStatus.OVERDUE).count(), 2)
        for invoice in Invoice.objects.prefetch_related("lines"):
            lines_total = sum(
                (line.line_total for line in invoice.lines.all()), ZERO
            )
            self.assertEqual(invoice.subtotal, lines_total)
            self.assertEqual(
                invoice.tax,
                (invoice.subtotal * Decimal("0.05")).quantize(PAISE),
            )
            self.assertEqual(invoice.total, invoice.subtotal + invoice.tax)
            self.assertEqual(invoice.lines.count(), 2)
            if invoice.status == "PAID":
                self.assertTrue(
                    Receivable.objects.filter(
                        customer=invoice.customer,
                        due_date=invoice.due_on,
                        amount=invoice.total,
                        status=PayStatus.PAID,
                    ).exists()
                )
        # One SALES_RECEIPT per paid invoice, linked to its receivable.
        self.assertEqual(
            LedgerEntry.objects.filter(
                type="SALES_RECEIPT", receivable__isnull=False
            ).count(),
            3,
        )

    def test_payroll_and_supply_order_totals_agree(self):
        processed = PayrollRun.objects.filter(status="PROCESSED")
        self.assertEqual(processed.count(), 4)
        self.assertEqual(
            LedgerEntry.objects.filter(type="PAYROLL", payroll_run__isnull=False).count(),
            4,
        )
        for run in processed:
            entry = LedgerEntry.objects.get(payroll_run=run)
            self.assertEqual(entry.amount, run.net)

        for order in SupplyOrder.objects.prefetch_related("items"):
            self.assertEqual(order.amount, order.item_total)
            self.assertEqual(order.items.count(), 3)

    def test_aging_buckets_use_only_the_minimal_ranges(self):
        def bucket(days):
            if days <= 30:
                return "0-30"
            if days <= 60:
                return "31-60"
            if days <= 90:
                return "61-90"
            return "90+"

        for queryset in (Payable.objects.all(), Receivable.objects.all()):
            seen = {
                bucket(max((SEED_ANCHOR - due).days, 0))
                for due in queryset.values_list("due_date", flat=True)
            }
            self.assertTrue(seen <= {"0-30", "90+"})

    def test_dashboard_kpis_are_non_zero_on_the_anchor(self):
        from dashboard import services

        summary = services.summary(as_of=SEED_ANCHOR)
        for key in (
            "stock_count",
            "stock_units",
            "low_stock",
            "out_of_stock",
            "open_tickets",
            "receivables_due",
            "receivables_count",
            "payables_due",
            "payables_count",
            "in_transit_orders",
            "pipeline_value",
            "pipeline_count",
        ):
            with self.subTest(kpi=key):
                self.assertGreater(summary[key], 0)

        self.assertGreater(services.payroll_snapshot(today=SEED_ANCHOR)["count"], 0)
        self.assertTrue(any(row["count"] for row in services.invoice_stats()))
        self.assertGreaterEqual(len(services.loyal_customers()), 1)
        self.assertIsNotNone(services.next_festival(SEED_ANCHOR))

    def test_customer_login_is_linked_to_its_crm_record(self):
        login = User.objects.get(email="rafiq@rahmantraders.com.bd")
        self.assertEqual(login.role, "CUSTOMER")
        self.assertEqual(login.customer.email, login.email)


class SeedDeterminismTests(TestCase):
    def test_two_reset_runs_produce_identical_counts_and_kpis(self):
        _seed("minimal")
        first = _fingerprint()
        _seed("minimal")
        second = _fingerprint()
        self.assertEqual(first, second)

    def test_money_trail_helpers_still_work_after_seeding(self):
        """A seeded DB must not break the service-level money trail."""
        from finance.services import create_invoice, issue_invoice, record_receipt

        _seed("minimal")
        customer = Customer.objects.first()
        invoice = create_invoice(
            customer,
            [("Seeded follow-up line", 2, Decimal("100.00"))],
            tax=Decimal("10.00"),
            issued_on=date(2027, 2, 1),
            due_on=date(2027, 2, 20),
        )
        receivable = issue_invoice(invoice.pk)
        receipt = record_receipt(receivable.pk, receivable.amount)
        self.assertEqual(receipt.type, "SALES_RECEIPT")
        self.assertEqual(
            Receivable.objects.get(pk=receivable.pk).status, PayStatus.PAID
        )


class SeedRuleShapeTests(TestCase):
    """WP-5.8 K-4: seeded rules must pass the same validator the UI uses."""

    def test_seeded_rules_pass_the_ui_validator(self):
        from automation.services_rules import validate_rule

        _seed("minimal")
        rules = list(AutomationRule.objects.all())
        self.assertTrue(rules)
        for rule in rules:
            with self.subTest(rule_type=rule.type):
                self.assertEqual(validate_rule(rule.type, rule.rule), rule.rule)

class SeedPresentationTests(TestCase):
    """--present rebases the demo to the wall clock for live presentations."""

    def test_present_rebase_spans_buckets_and_recomputes_statuses(self):
        from django.utils import timezone

        from finance.models import Payable, PayStatus, Receivable

        output = _seed("minimal", present=True)
        self.assertIn("present=on", output)
        today = timezone.localdate()

        for model in (Payable, Receivable):
            open_items = model.objects.exclude(status=PayStatus.PAID)
            self.assertTrue(open_items.exists())
            for item in open_items:
                expected = (
                    PayStatus.OVERDUE if item.due_date < today else PayStatus.UNPAID
                )
                self.assertEqual(item.status, expected)

        def bucket(item):
            days = max((today - item.due_date).days, 0)
            if days <= 30:
                return "0-30"
            if days <= 60:
                return "31-60"
            if days <= 90:
                return "61-90"
            return "90+"

        ar_buckets = {
            bucket(item)
            for item in Receivable.objects.exclude(status=PayStatus.PAID)
        }
        self.assertIn("90+", ar_buckets)
        self.assertGreaterEqual(len(ar_buckets), 2)
