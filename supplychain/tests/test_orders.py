"""View tests for suppliers, supply orders and receive (WP-2.5)."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.tests.base import RoleTestCase
from finance.models import FinanceType, LedgerEntry
from inventory.models import StockItem
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplierKind,
    SupplyOrder,
    SupplyOrderItem,
)
from supplychain.services import receive_order
from supplychain.views_orders import allowed_next_statuses


class SupplyBase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("MANAGER")
        self.intl = Supplier.objects.create(
            name="Shenzhen Fabrics",
            contact_person="Li Wei",
            phone="+86 755 1234",
            email="orders@shenzhen.example",
            country="China",
            kind=SupplierKind.INTERNATIONAL,
            is_active=True,
        )
        self.local = Supplier.objects.create(
            name="Dhaka Textiles",
            contact_person="Rahim Uddin",
            phone="+880 1712 000000",
            email="sales@dhaka-textiles.example",
            country="Bangladesh",
            kind=SupplierKind.LOCAL_VENDOR,
            is_active=True,
        )

    # -- fixtures ---------------------------------------------------------
    def make_order(
        self,
        reference,
        *,
        kind=OrderKind.IMPORT,
        status=OrderStatus.PLACED,
        region="",
        supplier=None,
        expected_date=None,
        amount=Decimal("0.00"),
    ):
        return SupplyOrder.objects.create(
            reference=reference,
            supplier=supplier or (self.local if kind == OrderKind.LOCAL_VENDOR else self.intl),
            kind=kind,
            region=region,
            status=status,
            expected_date=expected_date,
            amount=amount,
        )

    def add_line(self, order, quantity=1, unit_price="10.00", stock_item=None, description="Item"):
        return SupplyOrderItem.objects.create(
            order=order,
            stock_item=stock_item,
            description=description,
            quantity=quantity,
            unit_price=Decimal(unit_price),
        )

    def make_stock(self, sku="DEN-001", name="Blue Denim", quantity=0, reorder_level=10, *,
                   supplier=None):
        return StockItem.objects.create(
            name=name,
            sku=sku,
            quantity=quantity,
            reorder_level=reorder_level,
            supplier=supplier or self.intl,
        )

    def management(self, total=0, initial=0):
        return {
            "items-TOTAL_FORMS": str(total),
            "items-INITIAL_FORMS": str(initial),
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
        }

    def order_payload(self, supplier=None, kind=OrderKind.IMPORT, **extra):
        payload = {
            "supplier": (supplier or self.intl).pk,
            "kind": kind,
            "region": "",
            "expected_date": "2026-12-31",
        }
        payload.update(extra)
        return payload

    def line_payload(self, index, *, stock_item=None, description="", quantity="1",
                     unit_price="10.00"):
        return {
            f"items-{index}-stock_item": stock_item.pk if stock_item else "",
            f"items-{index}-description": description,
            f"items-{index}-quantity": quantity,
            f"items-{index}-unit_price": unit_price,
        }


class SupplierViewTests(SupplyBase):
    def test_supplier_create_and_edit(self):
        response = self.client.post(
            reverse("supplychain:supplier_edit"),
            {
                "name": "Chattogram Traders",
                "contact_person": "Nasir",
                "phone": "+880 1812 111111",
                "email": "nasir@ctg.example",
                "country": "Bangladesh",
                "kind": SupplierKind.LOCAL_VENDOR,
                "is_active": "on",
            },
        )
        self.assertRedirects(response, reverse("supplychain:supplier_list"))
        supplier = Supplier.objects.get(name="Chattogram Traders")
        self.assertTrue(supplier.is_active)

        edit_url = reverse("supplychain:supplier_edit", kwargs={"pk": supplier.pk})
        response = self.client.post(
            edit_url,
            {
                "name": "Chattogram Traders Ltd.",
                "contact_person": "Nasir",
                "phone": "+880 1812 111111",
                "email": "nasir@ctg.example",
                "country": "Bangladesh",
                "kind": SupplierKind.LOCAL_VENDOR,
                "is_active": "on",
            },
        )
        self.assertRedirects(response, reverse("supplychain:supplier_list"))
        supplier.refresh_from_db()
        self.assertEqual(supplier.name, "Chattogram Traders Ltd.")

    def test_supplier_list_search_kind_and_active_filters(self):
        inactive = Supplier.objects.create(
            name="Old Vendor",
            kind=SupplierKind.LOCAL_VENDOR,
            is_active=False,
        )
        url = reverse("supplychain:supplier_list")

        response = self.client.get(url, {"q": "Shenzhen"})
        names = [row.name for row in response.context["suppliers"]]
        self.assertEqual(names, ["Shenzhen Fabrics"])

        response = self.client.get(url, {"kind": SupplierKind.LOCAL_VENDOR})
        names = {row.name for row in response.context["suppliers"]}
        self.assertEqual(names, {"Dhaka Textiles", "Old Vendor"})

        response = self.client.get(url, {"active": "inactive"})
        names = [row.name for row in response.context["suppliers"]]
        self.assertEqual(names, [inactive.name])

    def test_supplier_csv_export_uses_filters(self):
        response = self.client.get(
            reverse("supplychain:supplier_export"),
            {"kind": SupplierKind.INTERNATIONAL},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        body = b"".join(response.streaming_content).decode("utf-8")
        self.assertIn("name,contact_person,phone,email,country,kind,is_active", body)
        self.assertIn("Shenzhen Fabrics", body)
        self.assertNotIn("Dhaka Textiles", body)


class OrderListTests(SupplyBase):
    def test_tabs_filter_by_kind_and_local_pending_status(self):
        imported = self.make_order("IMP-2026-001", status=OrderStatus.PLACED)
        local_pending = self.make_order(
            "LOC-2026-001", kind=OrderKind.LOCAL_VENDOR, status=OrderStatus.PLACED
        )
        local_delivered = self.make_order(
            "LOC-2026-002", kind=OrderKind.LOCAL_VENDOR, status=OrderStatus.DELIVERED
        )
        url = reverse("supplychain:order_list")

        response = self.client.get(url)
        refs = {row.reference for row in response.context["orders"]}
        self.assertIn(imported.reference, refs)
        self.assertNotIn(local_pending.reference, refs)

        response = self.client.get(url, {"tab": "local"})
        refs = {row.reference for row in response.context["orders"]}
        self.assertEqual(refs, {local_pending.reference})
        self.assertNotIn(local_delivered.reference, refs)

    def test_region_and_reference_filters(self):
        dhaka = self.make_order("IMP-2026-010", status=OrderStatus.PLACED, region="Dhaka")
        self.make_order("IMP-2026-011", status=OrderStatus.PLACED, region="Chattogram")
        url = reverse("supplychain:order_list")

        response = self.client.get(url, {"region": "Dhaka"})
        self.assertEqual(
            [row.reference for row in response.context["orders"]],
            [dhaka.reference],
        )

        response = self.client.get(url, {"q": "IMP-2026-010"})
        self.assertEqual(
            [row.reference for row in response.context["orders"]],
            [dhaka.reference],
        )

    def test_order_list_query_budget_with_fifty_orders(self):
        for index in range(50):
            self.make_order(
                f"IMP-2026-{index:03d}",
                status=OrderStatus.PLACED,
                region="Dhaka" if index % 2 else "Chattogram",
            )

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("supplychain:order_list"))
        self.assertLessEqual(len(queries), 15)
        self.assertEqual(response.status_code, 200)


class OrderCreateTests(SupplyBase):
    def test_order_create_total_equals_sum_of_line_totals_and_redirects(self):
        item = self.make_stock(quantity=5)
        payload = self.order_payload()
        payload.update(self.management(total=2))
        payload.update(
            self.line_payload(
                0,
                stock_item=item,
                description=item.name,
                quantity="3",
                unit_price="250.50",
            )
        )
        payload.update(
            self.line_payload(
                1,
                description="Silk scarf (new product)",
                quantity="2",
                unit_price="100.00",
            )
        )

        response = self.client.post(reverse("supplychain:order_create"), payload)

        order = SupplyOrder.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("supplychain:order_detail", kwargs={"pk": order.pk}),
        )
        self.assertEqual(order.kind, OrderKind.IMPORT)
        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(
            order.amount,
            sum((line.line_total for line in order.items.all()), Decimal("0.00")),
        )
        self.assertEqual(order.amount, Decimal("951.50"))

    def test_formset_requires_at_least_one_line(self):
        payload = self.order_payload()
        payload.update(self.management(total=0))

        response = self.client.post(reverse("supplychain:order_create"), payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(SupplyOrder.objects.count(), 0)
        self.assertContains(response, "Add at least one order line")

    def test_formset_rejects_line_without_description_or_stock_item(self):
        payload = self.order_payload()
        payload.update(self.management(total=1))
        payload.update(
            self.line_payload(0, description="", quantity="2", unit_price="10.00")
        )

        response = self.client.post(reverse("supplychain:order_create"), payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(SupplyOrder.objects.count(), 0)
        self.assertContains(response, "Enter a description or pick an existing stock item")

    def test_prefill_from_items_uses_shortfall_or_one(self):
        low = self.make_stock(sku="LOW-1", name="Low Item", quantity=3, reorder_level=10)
        healthy = self.make_stock(sku="OK-1", name="Healthy Item", quantity=25, reorder_level=10)
        url = reverse("supplychain:order_create")

        response = self.client.get(url, {"items": f"{low.pk},{healthy.pk}"})

        formset = response.context["formset"]
        self.assertEqual(len(formset.initial_extra), 2)
        first, second = formset.forms[0], formset.forms[1]
        self.assertEqual(first.initial["stock_item"], low.pk)
        self.assertEqual(first.initial["quantity"], 7)
        self.assertEqual(second.initial["stock_item"], healthy.pk)
        self.assertEqual(second.initial["quantity"], 1)
        self.assertEqual(response.context["form"].initial["supplier"], self.intl.pk)
        self.assertEqual(response.context["form"].initial["kind"], OrderKind.IMPORT)
        self.assertContains(response, "Low Item")
        self.assertContains(response, "Healthy Item")


class TransitionTests(SupplyBase):
    def test_transition_map_only_offers_legal_next_statuses(self):
        import_cases = [
            (OrderStatus.DRAFT, [OrderStatus.PLACED, OrderStatus.CANCELLED]),
            (OrderStatus.PLACED, [OrderStatus.IN_TRANSIT, OrderStatus.CANCELLED]),
            (
                OrderStatus.IN_TRANSIT,
                [OrderStatus.AT_CUSTOMS, OrderStatus.DELIVERED, OrderStatus.CANCELLED],
            ),
            (OrderStatus.AT_CUSTOMS, [OrderStatus.DELIVERED, OrderStatus.CANCELLED]),
            (OrderStatus.DELIVERED, []),
            (OrderStatus.CANCELLED, []),
        ]
        for status, expected in import_cases:
            with self.subTest(kind=OrderKind.IMPORT, status=status):
                order = SimpleNamespace(kind=OrderKind.IMPORT, status=status)
                self.assertEqual(allowed_next_statuses(order), expected)

        local_cases = [
            (OrderStatus.DRAFT, [OrderStatus.PLACED, OrderStatus.CANCELLED]),
            (OrderStatus.PLACED, [OrderStatus.DELIVERED, OrderStatus.CANCELLED]),
            (OrderStatus.DELIVERED, []),
            (OrderStatus.CANCELLED, []),
        ]
        for status, expected in local_cases:
            with self.subTest(kind=OrderKind.LOCAL_VENDOR, status=status):
                order = SimpleNamespace(kind=OrderKind.LOCAL_VENDOR, status=status)
                self.assertEqual(allowed_next_statuses(order), expected)

    def test_legal_transition_posts_and_redirects(self):
        order = self.make_order("IMP-2026-001", status=OrderStatus.DRAFT)

        response = self.client.post(
            reverse("supplychain:order_status", kwargs={"pk": order.pk}),
            {"status": OrderStatus.PLACED},
        )

        self.assertRedirects(
            response,
            reverse("supplychain:order_detail", kwargs={"pk": order.pk}),
            fetch_redirect_response=False,
        )
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PLACED)

    def test_detail_select_only_lists_legal_next_statuses(self):
        order = self.make_order("IMP-2026-001", status=OrderStatus.IN_TRANSIT)

        response = self.client.get(
            reverse("supplychain:order_detail", kwargs={"pk": order.pk})
        )

        self.assertContains(response, 'name="status"')
        self.assertContains(response, 'value="AT_CUSTOMS"')
        self.assertContains(response, 'value="DELIVERED"')
        self.assertContains(response, 'value="CANCELLED"')
        self.assertNotContains(response, 'value="PLACED"')
        self.assertNotContains(response, 'value="DRAFT"')

    def test_illegal_transition_is_rejected(self):
        stock = self.make_stock(quantity=0)
        order = self.make_order("IMP-2026-001", status=OrderStatus.DRAFT)
        self.add_line(order, quantity=5, unit_price="10.00", stock_item=stock)

        response = self.client.post(
            reverse("supplychain:order_status", kwargs={"pk": order.pk}),
            {"status": OrderStatus.DELIVERED},
        )

        self.assertRedirects(
            response,
            reverse("supplychain:order_detail", kwargs={"pk": order.pk}),
            fetch_redirect_response=False,
        )
        order.refresh_from_db()
        stock.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DRAFT)
        self.assertEqual(stock.quantity, 0)
        self.assertEqual(LedgerEntry.objects.count(), 0)


class ReceiveTests(SupplyBase):
    def test_status_delivered_calls_receive_once_and_disables_button(self):
        stock = self.make_stock(quantity=0)
        order = self.make_order("IMP-2026-001", status=OrderStatus.IN_TRANSIT)
        self.add_line(order, quantity=5, unit_price="100.00", stock_item=stock)

        response = self.client.post(
            reverse("supplychain:order_status", kwargs={"pk": order.pk}),
            {"status": OrderStatus.DELIVERED},
        )
        self.assertEqual(response.status_code, 302)

        order.refresh_from_db()
        stock.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(stock.quantity, 5)
        self.assertEqual(LedgerEntry.objects.count(), 1)
        ledger = LedgerEntry.objects.get()
        self.assertEqual(ledger.type, FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(ledger.amount, Decimal("500.00"))

        detail = self.client.get(
            reverse("supplychain:order_detail", kwargs={"pk": order.pk})
        )
        self.assertFalse(detail.context["can_receive"])
        self.assertContains(detail, "Delivered")
        self.assertContains(detail, "disabled")
        self.assertNotContains(detail, 'name="status"')

    def test_receive_button_calls_service_once_and_double_submit_is_guarded(self):
        stock = self.make_stock(quantity=1)
        order = self.make_order(
            "LOC-2026-001",
            kind=OrderKind.LOCAL_VENDOR,
            status=OrderStatus.PLACED,
        )
        self.add_line(order, quantity=4, unit_price="50.00", stock_item=stock)
        url = reverse("supplychain:order_receive", kwargs={"pk": order.pk})

        with patch(
            "supplychain.views_orders.receive_order", wraps=receive_order
        ) as mocked:
            response = self.client.post(url)
            self.assertEqual(mocked.call_count, 1)

        self.assertEqual(response.status_code, 302)
        stock.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(stock.quantity, 5)
        self.assertEqual(LedgerEntry.objects.count(), 1)
        self.assertEqual(stock.movements.count(), 1)

        # Replaying the POST still redirects, but the service guard prevents a
        # second stock movement or ledger entry.
        second = self.client.post(url)
        self.assertEqual(second.status_code, 302)
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, 5)
        self.assertEqual(stock.movements.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_receive_on_placed_import_is_rejected_by_the_service(self):
        stock = self.make_stock(quantity=0)
        order = self.make_order("IMP-2026-001", status=OrderStatus.PLACED)
        self.add_line(order, quantity=5, unit_price="10.00", stock_item=stock)

        response = self.client.post(
            reverse("supplychain:order_receive", kwargs={"pk": order.pk})
        )

        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        stock.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertEqual(stock.quantity, 0)
        self.assertEqual(LedgerEntry.objects.count(), 0)


class RoleAndEdgeTests(SupplyBase):
    def test_supply_routes_allow_manager_and_hr_only(self):
        order = self.make_order("IMP-2026-001")
        urls = [
            reverse("supplychain:order_list"),
            reverse("supplychain:order_create"),
            reverse("supplychain:order_detail", kwargs={"pk": order.pk}),
            reverse("supplychain:supplier_list"),
            reverse("supplychain:supplier_edit"),
        ]
        for role, expected in [
            ("MANAGER", 200),
            ("HR_FINANCE", 200),
            ("SUPPORT", 403),
            ("MARKETING", 403),
            ("CUSTOMER", 403),
        ]:
            self.login_as(role)
            for url in urls:
                with self.subTest(role=role, url=url):
                    self.assertEqual(self.client.get(url).status_code, expected)

    def test_missing_order_redirects_to_list(self):
        response = self.client.get(
            reverse("supplychain:order_detail", kwargs={"pk": 99999})
        )
        self.assertRedirects(
            response,
            reverse("supplychain:order_list"),
            fetch_redirect_response=False,
        )