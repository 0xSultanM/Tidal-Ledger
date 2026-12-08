"""WP-3.6 — customer directory + 360 profile (S4/M12).

Covers directory composition (search across five fields, area filter,
pagination, empty state), the 360 blocks and their one-query budgets, the
loyalty flag, the ticket prefill link, CSV round-trip and the role matrix.
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

from django.urls import reverse

from core.csvio import get_spec, read_csv, validate_rows
from core.tests.base import RoleTestCase
from finance.models import Invoice, InvoiceStatus
from sales.models import SalesOpportunity, SalesStage
from support.models import Customer, Ticket
from support.services_loyalty import is_loyal
from support.views_customers import (
    CUSTOMER_CSV_HEADER,
    _deals,
    _open_tickets,
    _purchase_history,
)

ALLOWED = ("MANAGER", "MARKETING", "HR_FINANCE", "SUPPORT")


class CustomerDirectoryTestCase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.dhaka = Customer.objects.create(
            name="Md. Rafiqul Islam",
            company="Rahman Traders",
            email="rafiq@rahmantraders.test",
            phone="+8801812345601",
            area="Dhaka",
            since=date(2019, 3, 12),
        )
        self.ctg = Customer.objects.create(
            name="Abdul Karim",
            company="Chattogram Steel Mart",
            email="karim@ctgsteel.test",
            phone="+8801812345613",
            area="Chattogram",
            since=date(2018, 11, 20),
        )
        self.sylhet = Customer.objects.create(
            name="Nusrat Jahan",
            company="Nusrat Fashion House",
            email="nusrat@fashion.test",
            phone="+8801812345602",
            area="Sylhet",
            since=date(2021, 7, 5),
        )

    # -- directory ---------------------------------------------------------
    def test_search_matches_name_company_email_phone_and_area(self):
        self.login_as("SUPPORT")
        url = reverse("support:customer_list")
        cases = {
            "Rafiqul": self.dhaka,
            "Fashion House": self.sylhet,
            "ctgsteel": self.ctg,
            "1812345613": self.ctg,
            "Sylhet": self.sylhet,
        }
        for term, expected in cases.items():
            with self.subTest(term=term):
                response = self.client.get(url, {"q": term})
                self.assertEqual(response.status_code, 200)
                pks = [row.pk for row in response.context["customers"]]
                self.assertIn(expected.pk, pks)

    def test_area_filter_composes_with_search(self):
        self.login_as("HR_FINANCE")
        url = reverse("support:customer_list")
        response = self.client.get(url, {"area": "Dhaka"})
        self.assertEqual(
            [row.pk for row in response.context["customers"]], [self.dhaka.pk]
        )
        self.assertEqual(response.context["filters_count"], 1)

        response = self.client.get(url, {"area": "Dhaka", "q": "Chattogram"})
        self.assertEqual(list(response.context["customers"]), [])

    def test_directory_paginates_twenty_per_page(self):
        for index in range(22):
            Customer.objects.create(
                name=f"Extra Customer {index:02d}",
                company=f"Extra {index:02d}",
                email=f"extra{index:02d}@example.test",
                phone=f"+880170000{index:04d}",
                area="Dhaka",
                since=date(2024, 1, 1),
            )
        self.login_as("MARKETING")
        url = reverse("support:customer_list")
        first = self.client.get(url)
        second = self.client.get(url, {"page": 2})
        self.assertEqual(len(first.context["customers"]), 20)
        self.assertEqual(first.context["page_obj"].paginator.count, 25)
        self.assertEqual(len(second.context["customers"]), 5)

    def test_directory_empty_state(self):
        self.login_as("MANAGER")
        response = self.client.get(
            reverse("support:customer_list"), {"q": "no-such-customer"}
        )
        self.assertContains(response, "No customers match")
        self.assertContains(response, "Clear filters")

    def test_directory_roles(self):
        self.assert_role_matrix(
            reverse("support:customer_list"), allowed=list(ALLOWED)
        )

    # -- 360 profile -------------------------------------------------------
    def _make_invoice(self, customer, number="INV-2026-001", status=InvoiceStatus.SENT):
        return Invoice.objects.create(
            number=number,
            customer=customer,
            issued_on=date(2026, 12, 1),
            due_on=date(2026, 12, 31),
            subtotal=Decimal("12500.00"),
            tax=Decimal("0.00"),
            status=status,
        )

    def _make_ticket(self, customer, title="Damaged delivery"):
        return Ticket.objects.create(
            customer=customer,
            title=title,
            description="Three panels arrived cracked.",
            source=Ticket.TicketSource.WHATSAPP,
            status=Ticket.TicketStatus.OPEN,
        )

    def _make_deal(self, customer, title="LED restock", amount="75000.00", stage=SalesStage.NEGOTIATION):
        return SalesOpportunity.objects.create(
            customer=customer,
            title=title,
            amount=Decimal(amount),
            stage=stage,
            expected_close_date=date(2027, 1, 15),
        )

    def test_360_shows_invoices_open_tickets_and_deals(self):
        invoice = self._make_invoice(self.dhaka)
        ticket = self._make_ticket(self.dhaka)
        deal = self._make_deal(self.dhaka)
        self.login_as("MANAGER")
        response = self.client.get(
            reverse("support:customer_detail", args=[self.dhaka.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, invoice.number)
        self.assertContains(response, "12,500.00")
        self.assertContains(response, ticket.title)
        self.assertContains(response, deal.title)
        self.assertContains(response, "75,000.00")
        self.assertContains(response, "Create ticket for this customer")

    def test_360_blocks_each_use_at_most_two_queries(self):
        invoice = self._make_invoice(self.dhaka)
        ticket = self._make_ticket(self.dhaka)
        self._make_deal(self.dhaka)
        with self.assertNumQueries(1):
            self.assertEqual(list(_purchase_history(self.dhaka)), [invoice])
        with self.assertNumQueries(1):
            self.assertEqual(list(_open_tickets(self.dhaka)), [ticket])
        with self.assertNumQueries(1):
            self.assertEqual(len(list(_deals(self.dhaka))), 1)
        with self.assertNumQueries(1):
            self.assertFalse(is_loyal(self.dhaka))

    def test_360_loyalty_flag_uses_shared_rule(self):
        for index in range(3):
            self._make_deal(
                self.dhaka,
                title=f"Won {index}",
                amount="1000.00",
                stage=SalesStage.WON,
            )
        self.login_as("MARKETING")
        response = self.client.get(
            reverse("support:customer_detail", args=[self.dhaka.pk])
        )
        self.assertContains(response, "Loyal customer")

        response = self.client.get(
            reverse("support:customer_detail", args=[self.ctg.pk])
        )
        self.assertContains(response, "Not yet loyal")

    def test_360_create_ticket_link_passes_customer_param(self):
        self.login_as("SUPPORT")
        response = self.client.get(
            reverse("support:customer_detail", args=[self.dhaka.pk])
        )
        expected = f"{reverse('support:ticket_create')}?customer={self.dhaka.pk}"
        self.assertContains(response, expected)
        # W12 wires TicketCreateForm(initial={"customer": request.GET[...]}).
        self.assertEqual(
            self.client.get(
                reverse("support:ticket_create"),
                {"customer": self.dhaka.pk},
            ).status_code,
            200,
        )

    def test_360_roles(self):
        url = reverse("support:customer_detail", args=[self.dhaka.pk])
        self.assert_role_matrix(url, allowed=list(ALLOWED))

    # -- CSV ---------------------------------------------------------------
    def test_directory_export_header_round_trips(self):
        bengali = Customer.objects.create(
            name="রহমান ট্রেডার্স",
            company="Rahman Traders",
            email="bangla@example.test",
            phone="+8801812345699",
            area="Dhaka",
            since=date(2019, 3, 12),
            notes="Long-standing retailer.",
        )
        self.login_as("MANAGER")
        response = self.client.get(reverse("support:customer_export"))
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content)
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        headers, rows, _encoding = read_csv(io.BytesIO(content))
        self.assertEqual(headers, list(CUSTOMER_CSV_HEADER))
        self.assertEqual(len(rows), 4)

        spec = get_spec("customers")
        if getattr(spec, "available", False):  # pragma: no cover - W13+
            results = validate_rows(spec, rows)
            self.assertFalse([result for result in results if not result.is_valid])
        else:
            self.assertIn("রহমান ট্রেডার্স", {row["name"] for row in rows})
            self.assertIn("Long-standing retailer.", {row["notes"] for row in rows})
            self.assertEqual(bengali.email, "bangla@example.test")

    def test_directory_export_respects_filters(self):
        self.login_as("MARKETING")
        response = self.client.get(
            reverse("support:customer_export"), {"area": "Sylhet"}
        )
        content = b"".join(response.streaming_content)
        headers, rows, _encoding = read_csv(io.BytesIO(content))
        self.assertEqual(headers, list(CUSTOMER_CSV_HEADER))
        self.assertEqual([row["email"] for row in rows], [self.sylhet.email])