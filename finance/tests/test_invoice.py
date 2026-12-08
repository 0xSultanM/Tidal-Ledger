"""Invoice screens + A4 print (WP-2.7 — H7/H8/H9).

Covers the acceptance list: Decimal subtotal/tax/total from the create form,
one Receivable per issued invoice (idempotent re-send), VOID/PAID guards, the
standalone A4 sheet (no app chrome, <2 s), list filters/summary/empty state,
post/redirect/get and the 01 §5 role matrix.
"""

from __future__ import annotations

import time
from datetime import date
from decimal import Decimal

from accounts.models import Role
from core.tests.base import RoleTestCase
from finance.forms_invoice import InvoiceLineFormSet
from finance.models import Invoice, InvoiceStatus, Receivable
from finance.services import create_invoice
from inventory.models import StockItem
from support.models import Customer


class InvoiceScreenTestCase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.customer = Customer.objects.create(
            name="Rahim Uddin",
            company="Rahim Traders",
            email="rahim@example.com",
            phone="01700000001",
            area="Dhaka",
            since=date(2025, 1, 1),
        )
        self.other_customer = Customer.objects.create(
            name="Karim Mia",
            company="Karim Enterprise",
            email="karim@example.com",
            since=date(2025, 3, 1),
        )
        self.stock = StockItem.objects.create(
            name="LED panel 40W",
            sku="LED-40",
            quantity=50,
            reorder_level=5,
        )
        self.invoice = create_invoice(
            self.customer,
            [("LED panel 40W", 2, Decimal("150.50"))],
            tax=Decimal("30.10"),
            issued_on=date(2027, 3, 1),
            due_on=date(2027, 3, 31),
        )
        self.prefix = InvoiceLineFormSet().prefix
        self.login_as(Role.HR_FINANCE)

    # -- helpers --------------------------------------------------------
    def _create_payload(self, **overrides):
        prefix = self.prefix
        data = {
            "customer": self.customer.pk,
            "issued_on": "2027-03-01",
            "due_on": "2027-03-31",
            "tax": "10.00",
            f"{prefix}-TOTAL_FORMS": "2",
            f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "0",
            f"{prefix}-MAX_NUM_FORMS": "1000",
            f"{prefix}-0-stock_item": "",
            f"{prefix}-0-description": "Setup fee",
            f"{prefix}-0-quantity": "1",
            f"{prefix}-0-unit_price": "500.00",
            f"{prefix}-1-stock_item": self.stock.pk,
            f"{prefix}-1-description": "",
            f"{prefix}-1-quantity": "2",
            f"{prefix}-1-unit_price": "10.05",
        }
        data.update(overrides)
        return data

    def _detail_url(self, invoice=None):
        invoice = invoice or self.invoice
        return self.url_of("finance:invoice_detail", invoice.pk)

    # -- create (H8) ----------------------------------------------------
    def test_create_with_lines_stores_decimal_subtotal_tax_and_total(self):
        response = self.client.post(
            self.url_of("finance:invoice_create"), self._create_payload()
        )

        invoice = Invoice.objects.order_by("-id").first()
        self.assertRedirects(response, self._detail_url(invoice))
        self.assertEqual(invoice.subtotal, Decimal("520.10"))
        self.assertEqual(invoice.tax, Decimal("10.00"))
        self.assertEqual(invoice.total, Decimal("530.10"))
        self.assertIsInstance(invoice.subtotal, Decimal)
        self.assertEqual(invoice.lines.count(), 2)
        self.assertEqual(invoice.status, InvoiceStatus.DRAFT)
        stock_line = invoice.lines.get(stock_item=self.stock)
        self.assertEqual(stock_line.description, "LED panel 40W (LED-40)")
        self.assertEqual(stock_line.line_total, Decimal("20.10"))

    def test_create_uses_post_redirect_get(self):
        response = self.client.post(
            self.url_of("finance:invoice_create"), self._create_payload()
        )
        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.order_by("-id").first()
        self.assertEqual(self.client.get(self._detail_url(invoice)).status_code, 200)

    def test_create_requires_at_least_one_line(self):
        prefix = self.prefix
        before = Invoice.objects.count()
        response = self.client.post(
            self.url_of("finance:invoice_create"),
            self._create_payload(
                **{
                    f"{prefix}-0-description": "",
                    f"{prefix}-0-quantity": "1",
                    f"{prefix}-0-unit_price": "",
                    f"{prefix}-1-stock_item": "",
                    f"{prefix}-1-quantity": "1",
                    f"{prefix}-1-unit_price": "",
                }
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add at least one invoice line")
        self.assertEqual(Invoice.objects.count(), before)

    def test_create_rejects_due_date_before_issue_date(self):
        before = Invoice.objects.count()
        response = self.client.post(
            self.url_of("finance:invoice_create"),
            self._create_payload(due_on="2027-02-01"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot precede the issue date")
        self.assertEqual(Invoice.objects.count(), before)

    # -- send / void (H9) -----------------------------------------------
    def test_send_creates_exactly_one_receivable(self):
        response = self.client.post(
            self.url_of("finance:invoice_send", self.invoice.pk)
        )
        self.assertRedirects(response, self._detail_url())

        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.SENT)
        self.assertEqual(Receivable.objects.count(), 1)
        receivable = Receivable.objects.get()
        self.assertEqual(receivable.customer, self.customer)
        self.assertEqual(receivable.amount, self.invoice.total)
        self.assertEqual(receivable.due_date, self.invoice.due_on)

    def test_reissuing_a_sent_invoice_reuses_the_same_receivable(self):
        url = self.url_of("finance:invoice_send", self.invoice.pk)
        self.client.post(url)
        first = Receivable.objects.get().pk

        self.client.post(url)
        self.assertEqual(Receivable.objects.count(), 1)
        self.assertEqual(Receivable.objects.get().pk, first)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.SENT)

    def test_void_invoice_cannot_be_reissued(self):
        self.client.post(self.url_of("finance:invoice_void", self.invoice.pk))
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.VOID)

        response = self.client.post(
            self.url_of("finance:invoice_send", self.invoice.pk), follow=True
        )
        self.assertContains(response, "cannot be issued")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.VOID)
        self.assertEqual(Receivable.objects.count(), 0)

    def test_paid_invoice_cannot_be_issued_or_voided(self):
        self.invoice.status = InvoiceStatus.PAID
        self.invoice.save(update_fields=["status"])

        response = self.client.post(
            self.url_of("finance:invoice_send", self.invoice.pk), follow=True
        )
        self.assertContains(response, "cannot be issued")

        response = self.client.post(
            self.url_of("finance:invoice_void", self.invoice.pk), follow=True
        )
        self.assertContains(response, "paid invoice cannot be voided")

        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.PAID)
        self.assertEqual(Receivable.objects.count(), 0)

    def test_send_and_void_are_safe_on_get(self):
        self.assertEqual(
            self.client.get(
                self.url_of("finance:invoice_send", self.invoice.pk)
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client.get(
                self.url_of("finance:invoice_void", self.invoice.pk)
            ).status_code,
            302,
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, InvoiceStatus.DRAFT)
        self.assertEqual(Receivable.objects.count(), 0)

    # -- detail + print (H9) --------------------------------------------
    def test_detail_shows_lines_and_decimal_totals(self):
        response = self.client.get(self._detail_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.invoice.number)
        self.assertContains(response, "LED panel 40W")
        self.assertContains(response, "৳ 331.10")

    def test_print_page_is_standalone_a4_and_has_no_app_chrome(self):
        response = self.client.get(
            self.url_of("finance:invoice_print", self.invoice.pk)
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="print-format" content="A4"')
        self.assertContains(response, "invoice-sheet")
        self.assertContains(response, self.invoice.number)
        self.assertContains(response, "৳ 331.10")
        self.assertNotContains(response, "app-topbar")
        self.assertNotContains(response, "app-sidebar")
        self.assertNotContains(response, "toast-stack")

    def test_print_renders_under_two_seconds(self):
        url = self.url_of("finance:invoice_print", self.invoice.pk)
        started = time.perf_counter()
        response = self.client.get(url)
        elapsed = time.perf_counter() - started
        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, 2.0)

    # -- list (H7) ------------------------------------------------------
    def test_list_filters_by_status_and_search(self):
        paid = create_invoice(
            self.other_customer,
            [("Consulting", 1, Decimal("900.00"))],
            issued_on=date(2027, 3, 2),
            due_on=date(2027, 4, 1),
            status=InvoiceStatus.PAID,
        )
        sent = create_invoice(
            self.other_customer,
            [("Delivery", 1, Decimal("50.00"))],
            issued_on=date(2027, 3, 3),
            due_on=date(2027, 4, 2),
            status=InvoiceStatus.SENT,
        )

        response = self.client.get(self.url_of("finance:invoice_list"), {"status": "DRAFT"})
        self.assertContains(response, self.invoice.number)
        self.assertNotContains(response, paid.number)
        self.assertNotContains(response, sent.number)

        response = self.client.get(
            self.url_of("finance:invoice_list"), {"q": "Karim"}
        )
        self.assertContains(response, paid.number)
        self.assertContains(response, sent.number)
        self.assertNotContains(response, self.invoice.number)

    def test_list_shows_totals_per_status_summary(self):
        create_invoice(
            self.other_customer,
            [("Consulting", 1, Decimal("900.00"))],
            issued_on=date(2027, 3, 2),
            due_on=date(2027, 4, 1),
            status=InvoiceStatus.PAID,
        )
        response = self.client.get(self.url_of("finance:invoice_list"))
        summary = {row["value"]: row for row in response.context["summary"]}

        self.assertEqual(summary["DRAFT"]["count"], 1)
        self.assertEqual(summary["DRAFT"]["total"], Decimal("331.10"))
        self.assertEqual(summary["PAID"]["count"], 1)
        self.assertEqual(summary["PAID"]["total"], Decimal("900.00"))
        self.assertEqual(summary["VOID"]["count"], 0)
        self.assertEqual(response.context["totals"]["total"], Decimal("1231.10"))

    def test_list_empty_states(self):
        response = self.client.get(
            self.url_of("finance:invoice_list"), {"q": "no-such-invoice"}
        )
        self.assertContains(response, "No invoices match these filters")

        Invoice.objects.all().delete()
        response = self.client.get(self.url_of("finance:invoice_list"))
        self.assertContains(response, "No invoices yet")

    # -- roles ----------------------------------------------------------
    def test_invoice_routes_follow_role_matrix(self):
        for name, args in (
            ("finance:invoice_list", ()),
            ("finance:invoice_create", ()),
            ("finance:invoice_detail", (self.invoice.pk,)),
            ("finance:invoice_print", (self.invoice.pk,)),
        ):
            with self.subTest(route=name):
                self.assert_role_matrix(
                    self.url_of(name, *args),
                    allowed=[Role.MANAGER, Role.HR_FINANCE],
                )

    def test_support_and_marketing_are_denied(self):
        for role in (Role.SUPPORT, Role.MARKETING, Role.CUSTOMER):
            self.login_as(role)
            with self.subTest(role=str(role)):
                self.assertEqual(
                    self.client.get(self.url_of("finance:invoice_list")).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(self._detail_url()).status_code, 403
                )