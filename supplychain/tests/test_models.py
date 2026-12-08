"""Model tests for supplychain (WP-1.2)."""

from decimal import Decimal

from django.test import TestCase

from inventory.models import StockItem
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplierKind,
    SupplyOrder,
    SupplyOrderItem,
)


class EnumTests(TestCase):
    def test_supplier_kind_values(self):
        self.assertEqual(
            [value for value, _ in SupplierKind.choices],
            ["INTERNATIONAL", "LOCAL_VENDOR"],
        )

    def test_order_kind_values(self):
        self.assertEqual(
            [value for value, _ in OrderKind.choices],
            ["IMPORT", "LOCAL_VENDOR"],
        )

    def test_order_status_values(self):
        self.assertEqual(
            [value for value, _ in OrderStatus.choices],
            [
                "DRAFT",
                "PLACED",
                "IN_TRANSIT",
                "AT_CUSTOMS",
                "DELIVERED",
                "CANCELLED",
            ],
        )


class SupplyOrderTests(TestCase):
    def make_supplier(self, **kwargs):
        defaults = {
            "name": "Shenzhen Fabrics",
            "contact_person": "Li Wei",
            "phone": "+86-755-1234",
            "email": "sales@example.cn",
            "country": "China",
            "kind": SupplierKind.INTERNATIONAL,
        }
        defaults.update(kwargs)
        return Supplier.objects.create(**defaults)

    def make_order(self, reference="IMP-2026-001", **kwargs):
        defaults = {
            "supplier": self.make_supplier(),
            "kind": OrderKind.IMPORT,
            "region": "",
            "amount": Decimal("1500.00"),
        }
        defaults.update(kwargs)
        return SupplyOrder.objects.create(reference=reference, **defaults)

    def test_next_reference_import_format_and_increment(self):
        self.assertEqual(
            SupplyOrder.next_reference(OrderKind.IMPORT, 2026),
            "IMP-2026-001",
        )
        self.make_order(reference="IMP-2026-014")
        self.assertEqual(
            SupplyOrder.next_reference(OrderKind.IMPORT, 2026),
            "IMP-2026-015",
        )

    def test_next_reference_local_vendor_prefix(self):
        self.assertEqual(
            SupplyOrder.next_reference(OrderKind.LOCAL_VENDOR, 2026),
            "LOC-2026-001",
        )
        self.make_order(
            reference="LOC-2026-001",
            kind=OrderKind.LOCAL_VENDOR,
            region="Dhaka",
        )
        self.assertEqual(
            SupplyOrder.next_reference(OrderKind.LOCAL_VENDOR, 2026),
            "LOC-2026-002",
        )

    def test_reference_is_unique(self):
        self.make_order(reference="IMP-2026-001")
        with self.assertRaises(Exception):
            self.make_order(reference="IMP-2026-001")

    def test_item_total_and_order_item_total(self):
        order = self.make_order()
        first = SupplyOrderItem.objects.create(
            order=order,
            description="Denim roll",
            quantity=3,
            unit_price=Decimal("250.50"),
        )
        SupplyOrderItem.objects.create(
            order=order,
            description="Thread spool",
            quantity=2,
            unit_price=Decimal("100.00"),
        )
        self.assertEqual(first.line_total, Decimal("751.50"))
        self.assertEqual(order.item_total, Decimal("951.50"))

    def test_stock_item_may_be_blank_for_new_products(self):
        order = self.make_order()
        line = SupplyOrderItem.objects.create(
            order=order,
            stock_item=None,
            description="New product sample",
            quantity=1,
            unit_price=Decimal("99.00"),
        )
        self.assertIsNone(line.stock_item)
        self.assertEqual(order.item_total, Decimal("99.00"))

    def test_track_incoming(self):
        incoming = self.make_order(
            reference="IMP-2026-001", status=OrderStatus.IN_TRANSIT
        )
        customs = self.make_order(
            reference="IMP-2026-002", status=OrderStatus.AT_CUSTOMS
        )
        self.make_order(reference="IMP-2026-003", status=OrderStatus.PLACED)
        self.make_order(reference="IMP-2026-004", status=OrderStatus.DELIVERED)

        self.assertCountEqual(
            SupplyOrder.track_incoming(),
            [incoming, customs],
        )

    def test_track_pending(self):
        pending = self.make_order(
            reference="IMP-2026-001", status=OrderStatus.PLACED
        )
        self.make_order(reference="IMP-2026-002", status=OrderStatus.DRAFT)
        self.make_order(reference="IMP-2026-003", status=OrderStatus.IN_TRANSIT)

        self.assertCountEqual(SupplyOrder.track_pending(), [pending])

    def test_track_area_order_is_case_insensitive(self):
        dhaka = self.make_order(
            reference="LOC-2026-001",
            kind=OrderKind.LOCAL_VENDOR,
            region="Dhaka",
        )
        self.make_order(
            reference="LOC-2026-002",
            kind=OrderKind.LOCAL_VENDOR,
            region="Chattogram",
        )
        self.assertCountEqual(SupplyOrder.track_area_order("dhaka"), [dhaka])

    def test_monitor_stock_joins_low_stock_items(self):
        item = StockItem.objects.create(
            name="Stretch Denim",
            sku="DEN-010",
            quantity=2,
            reorder_level=10,
        )
        order = self.make_order(status=OrderStatus.PLACED)
        SupplyOrderItem.objects.create(
            order=order,
            stock_item=item,
            description="Stretch Denim",
            quantity=50,
            unit_price=Decimal("300.00"),
        )
        self.assertCountEqual(SupplyOrder.monitor_stock(), [order])

    def test_timestamps_are_set(self):
        order = self.make_order()
        self.assertIsNotNone(order.created_at)
        self.assertIsNotNone(order.updated_at)
        self.assertIsNotNone(order.supplier.created_at)
        self.assertIsNotNone(order.supplier.updated_at)