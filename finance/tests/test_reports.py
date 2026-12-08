"""WP-4.4 — reports hub, financial / sales / ticket reports and CSV exports.

Acceptance rules covered here:

* finance totals equal a direct ORM ``Sum()`` (Decimal, no float drift);
* presets (``this_month`` / ``quarter`` / ``year`` / ``custom``) filter with a
  fixed ``as_of`` — assertions never depend on the wall clock;
* top products are ordered by revenue and ignore draft/void invoices;
* aging buckets sum to the open payable + receivable total;
* screen rows and CSV rows are the same data (BOM + header included);
* sales stock value/sales totals and the 12-month trend come from real ORM
  aggregates; the ticket report computes its own resolution rate;
* every report is printable (print button + global ``@media print``);
* role matrix: finance M/H, sales M/K, tickets M/S, hub all staff;
* generation stays under the NFR 2.4 two-second budget.
"""

from __future__ import annotations

import csv
import io
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from core.reports import amount_str, parse_range
from core.tests.base import RoleTestCase
from finance.models import (
    INFLOW_TYPES,
    OUTFLOW_TYPES,
    FinanceType,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    LedgerEntry,
    PayStatus,
    Payable,
    Receivable,
)
from inventory.models import StockItem, StockStatus
from sales.models import SalesOpportunity, SalesStage
from support.models import Customer, Ticket, TicketMessage
from supplychain.models import Supplier

FIXED_TODAY = date(2026, 12, 8)


class ReportTestCase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.customer = Customer.objects.create(
            name="Nusrat Jahan",
            company="Nusrat Enterprise",
            email="reports@example.test",
            area="Dhaka",
            since=date(2024, 1, 15),
        )
        self.supplier = Supplier.objects.create(name="Karim Bhai Electronics")

    # -- helpers ----------------------------------------------------------
    def ledger(self, finance_type, amount, day, description="Report entry"):
        return LedgerEntry.objects.create(
            type=finance_type,
            amount=Decimal(amount),
            date=day,
            description=description,
        )

    def stock(self, name, sku, quantity, reorder=5):
        return StockItem.objects.create(
            name=name, sku=sku, quantity=quantity, reorder_level=reorder
        )

    def invoice(self, number, issued_on, subtotal, *, tax="0.00",
                status=InvoiceStatus.SENT):
        return Invoice.objects.create(
            number=number,
            customer=self.customer,
            issued_on=issued_on,
            due_on=issued_on + timedelta(days=30),
            subtotal=Decimal(subtotal),
            tax=Decimal(tax),
            status=status,
        )

    def line(self, invoice, stock_item, quantity, unit_price):
        return InvoiceLine.objects.create(
            invoice=invoice,
            stock_item=stock_item,
            description=stock_item.name,
            quantity=quantity,
            unit_price=Decimal(unit_price),
        )

    def csv_rows(self, response):
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        text = response.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(text)))

    def get(self, name, **params):
        url = self.url_of(name)
        return self.client.get(url, params)

    # -- finance ----------------------------------------------------------
    def test_finance_totals_match_direct_orm_sums(self):
        self.ledger(FinanceType.SALES_RECEIPT, "1000.10", date(2026, 12, 1))
        self.ledger(FinanceType.OTHER_INCOME, "500.25", date(2026, 12, 15))
        self.ledger(FinanceType.RENT, "300.40", date(2026, 12, 5))
        self.ledger(FinanceType.TAX, "49.99", date(2026, 12, 20))

        self.login_as("HR_FINANCE")
        response = self.get(
            "finance:reports_finance",
            preset="custom",
            start="2026-12-01",
            end="2026-12-31",
            granularity="monthly",
        )
        self.assertEqual(response.status_code, 200)
        totals = response.context["totals"]

        entries = LedgerEntry.objects.filter(
            date__gte=date(2026, 12, 1), date__lte=date(2026, 12, 31)
        )
        expected_inflow = entries.filter(type__in=INFLOW_TYPES).aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")
        expected_outflow = entries.filter(type__in=OUTFLOW_TYPES).aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")

        self.assertEqual(totals["inflow"], Decimal("1500.35"))
        self.assertEqual(totals["inflow"], expected_inflow)
        self.assertEqual(totals["outflow"], Decimal("350.39"))
        self.assertEqual(totals["outflow"], expected_outflow)
        self.assertEqual(totals["net"], expected_inflow - expected_outflow)
        self.assertEqual(totals["net"], Decimal("1149.96"))

    def test_presets_filter_with_a_fixed_as_of(self):
        self.ledger(FinanceType.SALES_RECEIPT, "100.00", date(2026, 12, 2))
        self.ledger(FinanceType.SALES_RECEIPT, "200.00", date(2026, 11, 15))
        self.ledger(FinanceType.SALES_RECEIPT, "400.00", date(2026, 10, 5))
        self.ledger(FinanceType.SALES_RECEIPT, "800.00", date(2026, 2, 20))
        self.ledger(FinanceType.SALES_RECEIPT, "1600.00", date(2025, 12, 31))

        self.login_as("MANAGER")
        with patch("core.reports.timezone.localdate", return_value=FIXED_TODAY):
            month = self.get("finance:reports_finance")
            quarter = self.get("finance:reports_finance", preset="quarter")
            year = self.get("finance:reports_finance", preset="year")

        self.assertEqual(month.context["totals"]["inflow"], Decimal("100.00"))
        self.assertIn("This month", month.context["range_label"])
        self.assertEqual(quarter.context["totals"]["inflow"], Decimal("700.00"))
        self.assertEqual(year.context["totals"]["inflow"], Decimal("1500.00"))

    def test_custom_range_is_inclusive(self):
        self.ledger(FinanceType.RENT, "10.00", date(2026, 12, 7))
        self.ledger(FinanceType.RENT, "20.00", date(2026, 12, 8))
        self.ledger(FinanceType.RENT, "40.00", date(2026, 12, 9))

        self.login_as("MANAGER")
        response = self.get(
            "finance:reports_finance",
            preset="custom",
            start="2026-12-08",
            end="2026-12-08",
        )
        self.assertEqual(response.context["totals"]["outflow"], Decimal("20.00"))
        self.assertIn("08/12/2026", response.context["range_label"])

    def test_parse_range_quarter_and_label(self):
        class Request:
            GET = {"preset": "quarter"}

        start, end, label = parse_range(Request(), as_of=FIXED_TODAY)
        self.assertEqual(start, date(2026, 10, 1))
        self.assertEqual(end, FIXED_TODAY)
        self.assertIn("This quarter", label)

    def test_top_products_ordering_ignores_drafts(self):
        panel = self.stock("LED panel 40W", "EG-001", 20)
        driver = self.stock("LED driver", "EG-002", 20)
        free_text = self.stock("PET jar", "PK-003", 20)

        first = self.invoice("INV-R-001", date(2026, 12, 1), "250.00")
        self.line(first, panel, 2, "100.00")
        self.line(first, driver, 1, "50.00")
        second = self.invoice("INV-R-002", date(2026, 12, 5), "360.00")
        self.line(second, panel, 3, "120.00")
        draft = self.invoice(
            "INV-R-003", date(2026, 12, 6), "9999.00", status=InvoiceStatus.DRAFT
        )
        self.line(draft, free_text, 10, "999.90")

        self.login_as("MANAGER")
        response = self.get(
            "finance:reports_finance",
            preset="custom",
            start="2026-12-01",
            end="2026-12-31",
        )
        rows = response.context["product_rows"]
        self.assertEqual([row["sku"] for row in rows], ["EG-001", "EG-002"])
        self.assertEqual(rows[0]["quantity"], 5)
        self.assertEqual(rows[0]["revenue"], Decimal("560.00"))
        self.assertEqual(response.context["product_total"], Decimal("610.00"))

    def test_aging_buckets_sum_to_the_open_total(self):
        Payable.objects.create(
            supplier=self.supplier, amount=Decimal("100.00"), due_date=date(2026, 12, 5)
        )
        Payable.objects.create(
            supplier=self.supplier, amount=Decimal("200.00"), due_date=date(2026, 10, 15)
        )
        Payable.objects.create(
            supplier=self.supplier, amount=Decimal("400.00"), due_date=date(2026, 9, 1)
        )
        Payable.objects.create(
            supplier=self.supplier,
            amount=Decimal("999.00"),
            due_date=date(2026, 12, 2),
            status=PayStatus.PAID,
        )
        Receivable.objects.create(
            customer=self.customer, amount=Decimal("300.00"), due_date=date(2026, 12, 1)
        )

        self.login_as("HR_FINANCE")
        response = self.get(
            "finance:reports_finance",
            preset="custom",
            start="2026-12-01",
            end="2026-12-08",
        )
        aging = response.context["aging_totals"]
        expected = sum(
            (item.amount for item in Payable.objects.exclude(status=PayStatus.PAID)),
            Decimal("0.00"),
        ) + sum(
            (item.amount for item in Receivable.objects.exclude(status=PayStatus.PAID)),
            Decimal("0.00"),
        )
        self.assertEqual(aging["amount"], expected)
        self.assertEqual(aging["count"], 4)

        payable_rows = [
            row
            for row in response.context["aging_rows"]
            if row["kind"] == "Payables"
        ]
        self.assertEqual(
            sum(row["amount"] for row in payable_rows), Decimal("700.00")
        )
        buckets = {row["bucket"]: row["amount"] for row in payable_rows}
        self.assertEqual(buckets["0–30 days"], Decimal("100.00"))
        self.assertEqual(buckets["31–60 days"], Decimal("200.00"))
        self.assertEqual(buckets["90+ days"], Decimal("400.00"))

    def test_finance_summary_csv_matches_screen(self):
        self.ledger(FinanceType.SALES_RECEIPT, "120.00", date(2026, 12, 3))
        self.ledger(FinanceType.UTILITIES, "45.50", date(2026, 12, 4))

        self.login_as("HR_FINANCE")
        params = {
            "preset": "custom",
            "start": "2026-12-01",
            "end": "2026-12-31",
            "granularity": "daily",
        }
        page = self.get("finance:reports_finance", **params)
        export = self.get("finance:reports_finance_export", table="summary", **params)

        rows = self.csv_rows(export)
        self.assertEqual(rows[0], ["Period", "Inflow", "Outflow", "Net"])
        expected = [
            [
                row["period"],
                amount_str(row["inflow"]),
                amount_str(row["outflow"]),
                amount_str(row["net"]),
            ]
            for row in page.context["summary_rows"]
        ]
        self.assertEqual(rows[1:], expected)

    def test_preset_is_reflected_in_the_csv(self):
        self.ledger(FinanceType.SALES_RECEIPT, "100.00", date(2026, 12, 2))
        self.ledger(FinanceType.SALES_RECEIPT, "200.00", date(2026, 11, 15))

        self.login_as("MANAGER")
        with patch("core.reports.timezone.localdate", return_value=FIXED_TODAY):
            export = self.get("finance:reports_finance_export", table="summary")
        rows = self.csv_rows(export)
        inflow_total = sum(
            (Decimal(row[1]) for row in rows[1:] if row[1]), Decimal("0.00")
        )
        self.assertEqual(inflow_total, Decimal("100.00"))

    # -- sales ------------------------------------------------------------
    def test_sales_report_inventory_value_and_totals(self):
        panel = self.stock("LED panel 40W", "EG-101", 10)
        driver = self.stock("LED driver", "EG-102", 3, reorder=10)
        carton = self.stock("Corrugated carton", "PK-103", 0)

        sale = self.invoice("INV-S-001", date(2026, 12, 2), "500.00", tax="75.00")
        self.line(sale, panel, 2, "120.00")
        draft = self.invoice(
            "INV-S-002", date(2026, 12, 3), "9000.00", status=InvoiceStatus.DRAFT
        )
        self.line(draft, driver, 5, "1800.00")

        self.login_as("MARKETING")
        response = self.get(
            "sales:reports_sales",
            preset="custom",
            start="2026-12-01",
            end="2026-12-31",
            granularity="monthly",
        )
        self.assertEqual(response.context["stock_value"], Decimal("1200.00"))
        self.assertEqual(response.context["stock_units"], 13)

        rows = {row["status"]: row for row in response.context["stock_rows"]}
        self.assertEqual(rows[StockStatus.IN_STOCK]["units"], 10)
        self.assertEqual(rows[StockStatus.IN_STOCK]["value"], Decimal("1200.00"))
        self.assertEqual(rows[StockStatus.LOW_STOCK]["units"], 3)
        self.assertEqual(rows[StockStatus.LOW_STOCK]["value"], Decimal("0.00"))
        self.assertEqual(rows[StockStatus.OUT_OF_STOCK]["items"], 1)

        invoices = Invoice.objects.filter(
            status__in=(InvoiceStatus.SENT, InvoiceStatus.PAID, InvoiceStatus.OVERDUE),
            issued_on__gte=date(2026, 12, 1),
            issued_on__lte=date(2026, 12, 31),
        )
        expected_sales = invoices.aggregate(total=Sum("subtotal"))["total"] or Decimal(
            "0.00"
        )
        totals = response.context["sales_totals"]
        self.assertEqual(totals["sales"], expected_sales)
        self.assertEqual(totals["sales"], Decimal("500.00"))
        self.assertEqual(totals["tax"], Decimal("75.00"))
        self.assertEqual(totals["total"], Decimal("575.00"))

    def test_sales_trend_covers_twelve_months(self):
        self.invoice("INV-T-001", date(2026, 12, 3), "100.00")
        self.invoice("INV-T-002", date(2026, 11, 10), "200.00", status=InvoiceStatus.PAID)
        self.invoice("INV-T-003", date(2026, 1, 15), "300.00")
        self.invoice("INV-T-004", date(2025, 12, 20), "400.00")

        self.login_as("MANAGER")
        response = self.get(
            "sales:reports_sales",
            preset="custom",
            start="2026-12-01",
            end="2026-12-08",
        )
        rows = response.context["trend_rows"]
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["period"], "Jan 2026")
        self.assertEqual(rows[-1]["period"], "Dec 2026")
        self.assertEqual(response.context["trend_total"], Decimal("600.00"))
        self.assertEqual(
            sum(row["sales"] for row in rows), response.context["trend_total"]
        )

    def test_stage_funnel_and_its_csv(self):
        for amount, stage, close in (
            ("100.00", SalesStage.QUALIFIED, date(2026, 12, 5)),
            ("150.00", SalesStage.QUALIFIED, date(2026, 12, 6)),
            ("500.00", SalesStage.WON, date(2026, 12, 7)),
            ("900.00", SalesStage.LOST, date(2027, 1, 10)),
        ):
            SalesOpportunity.objects.create(
                customer=self.customer,
                title=f"Deal {stage} {close}",
                amount=Decimal(amount),
                stage=stage,
                expected_close_date=close,
            )

        self.login_as("MARKETING")
        params = {
            "preset": "custom",
            "start": "2026-12-01",
            "end": "2026-12-31",
        }
        page = self.get("sales:reports_sales", **params)
        rows = {row["stage"]: row for row in page.context["funnel_rows"]}
        self.assertEqual(rows[SalesStage.QUALIFIED]["count"], 2)
        self.assertEqual(rows[SalesStage.QUALIFIED]["amount"], Decimal("250.00"))
        self.assertEqual(rows[SalesStage.WON]["count"], 1)
        self.assertEqual(rows[SalesStage.LOST]["count"], 0)

        export = self.get("sales:reports_sales_export", table="funnel", **params)
        csv_rows = self.csv_rows(export)
        self.assertEqual(csv_rows[0], ["Stage", "Deals", "Value"])
        self.assertIn(["Qualified", "2", "250.00"], csv_rows)

    # -- support ----------------------------------------------------------
    def ticket(self, title, status, source, created, *, reply_at=None):
        ticket = Ticket.objects.create(
            customer=self.customer,
            title=title,
            description="Report fixture",
            source=source,
            status=status,
        )
        aware = timezone.make_aware(
            datetime.combine(created, datetime.min.time()) + timedelta(hours=9),
            timezone.get_current_timezone(),
        )
        Ticket.objects.filter(pk=ticket.pk).update(created_at=aware)
        ticket.refresh_from_db()
        if reply_at is not None:
            message = TicketMessage.objects.create(
                ticket=ticket,
                sender_user=self.support,
                body="We are on it.",
            )
            TicketMessage.objects.filter(pk=message.pk).update(created_at=reply_at)
        return ticket

    def test_ticket_report_resolution_rate_and_first_response(self):
        day = date(2026, 12, 1)
        tz = timezone.get_current_timezone()
        created = timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=9), tz)
        ticket = self.ticket(
            "Damaged LED drivers",
            Ticket.TicketStatus.RESOLVED,
            Ticket.TicketSource.WHATSAPP,
            day,
        )
        internal = TicketMessage.objects.create(
            ticket=ticket,
            sender_user=self.support,
            body="Internal note",
            is_internal_note=True,
        )
        TicketMessage.objects.filter(pk=internal.pk).update(
            created_at=created + timedelta(hours=1)
        )
        reply = TicketMessage.objects.create(
            ticket=ticket, sender_user=self.support, body="Replacement shipped."
        )
        TicketMessage.objects.filter(pk=reply.pk).update(
            created_at=created + timedelta(hours=3)
        )
        self.ticket(
            "Price list please",
            Ticket.TicketStatus.OPEN,
            Ticket.TicketSource.EMAIL,
            date(2026, 12, 2),
        )
        self.ticket(
            "Old complaint",
            Ticket.TicketStatus.CLOSED,
            Ticket.TicketSource.PHONE,
            date(2026, 11, 30),
        )

        self.login_as("SUPPORT")
        response = self.get(
            "support:reports_support",
            preset="custom",
            start="2026-12-01",
            end="2026-12-08",
        )
        self.assertEqual(response.context["ticket_total"], 2)
        self.assertEqual(response.context["resolved_count"], 1)
        self.assertEqual(response.context["resolution_rate"], Decimal("50.0"))
        self.assertEqual(response.context["resolution_display"], "50.0%")
        self.assertEqual(response.context["avg_first_response"], Decimal("3.0"))
        self.assertEqual(response.context["avg_first_response_display"], "3.0 h")

        statuses = {row["value"]: row["count"] for row in response.context["ticket_rows"]}
        self.assertEqual(statuses[Ticket.TicketStatus.OPEN], 1)
        self.assertEqual(statuses[Ticket.TicketStatus.RESOLVED], 1)
        self.assertEqual(statuses[Ticket.TicketStatus.NEW], 0)
        sources = {row["value"]: row["count"] for row in response.context["source_rows"]}
        self.assertEqual(sources[Ticket.TicketSource.WHATSAPP], 1)
        self.assertEqual(sources[Ticket.TicketSource.EMAIL], 1)

    def test_ticket_csv_matches_screen(self):
        self.ticket(
            "Email ticket",
            Ticket.TicketStatus.OPEN,
            Ticket.TicketSource.EMAIL,
            date(2026, 12, 4),
        )
        self.login_as("MANAGER")
        params = {
            "preset": "custom",
            "start": "2026-12-01",
            "end": "2026-12-08",
        }
        page = self.get("support:reports_support", **params)
        export = self.get("support:reports_support_export", table="status", **params)
        rows = self.csv_rows(export)
        self.assertEqual(rows[0], ["Status", "Tickets"])
        expected = [
            [row["label"], str(row["count"])] for row in page.context["ticket_rows"]
        ]
        self.assertEqual(rows[1:], expected)

    # -- hub, print, roles, performance ----------------------------------
    def test_hub_cards_follow_role_visibility(self):
        expected = {
            "MANAGER": {"finance", "sales", "trend", "support"},
            "HR_FINANCE": {"finance"},
            "MARKETING": {"sales", "trend"},
            "SUPPORT": {"support"},
        }
        for role, keys in expected.items():
            with self.subTest(role=role):
                self.login_as(role)
                response = self.get("core:reports_hub")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    {card["key"] for card in response.context["cards"]}, keys
                )

    def test_every_report_is_printable(self):
        self.login_as("MANAGER")
        pages = {
            "finance:reports_finance": 3,
            "sales:reports_sales": 4,
            "support:reports_support": 3,
        }
        for name, export_buttons in pages.items():
            with self.subTest(route=name):
                response = self.client.get(self.url_of(name))
                self.assertContains(response, 'data-action="print-report"')
                self.assertContains(
                    response, "Export selected CSV", count=export_buttons
                )
        css = (Path(settings.BASE_DIR) / "static/css/components.css").read_text()
        self.assertIn("@media print", css)

    def test_reports_role_matrix(self):
        self.assert_role_matrix(
            self.url_of("finance:reports_finance"),
            allowed=["MANAGER", "HR_FINANCE"],
        )
        self.assert_role_matrix(
            self.url_of("finance:reports_finance_export"),
            allowed=["MANAGER", "HR_FINANCE"],
        )
        self.assert_role_matrix(
            self.url_of("sales:reports_sales"),
            allowed=["MANAGER", "MARKETING"],
        )
        self.assert_role_matrix(
            self.url_of("sales:reports_sales_export"),
            allowed=["MANAGER", "MARKETING"],
        )
        self.assert_role_matrix(
            self.url_of("support:reports_support"),
            allowed=["MANAGER", "SUPPORT"],
        )
        self.assert_role_matrix(
            self.url_of("support:reports_support_export"),
            allowed=["MANAGER", "SUPPORT"],
        )
        self.assert_role_matrix(
            self.url_of("core:reports_hub"),
            allowed=["MANAGER", "HR_FINANCE", "SUPPORT", "MARKETING"],
        )

    def test_report_generation_stays_under_two_seconds(self):
        for index in range(120):
            self.ledger(
                FinanceType.SALES_RECEIPT if index % 2 else FinanceType.RENT,
                Decimal("10.00") + index,
                date(2026, 12, 1) + timedelta(days=index % 28),
            )
        self.login_as("HR_FINANCE")
        started = time.perf_counter()
        response = self.get(
            "finance:reports_finance",
            preset="custom",
            start="2026-12-01",
            end="2026-12-31",
            granularity="daily",
        )
        elapsed = time.perf_counter() - started
        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, 2.0)