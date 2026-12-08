"""Service tests for supplychain (WP-1.7)."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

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
from supplychain.services import (
    create_order,
    monitor_stock,
    receive_order,
    track_area_order,
    track_incoming,
    track_pending,
)


class SupplyChainServiceTests(TestCase):
    def make_user(self):
        return get_user_model().objects.create_user(
            email="manager@example.com", name="Manager", password="strong-pass-123"
        )

    def make_supplier(self, name="Shenzhen Fabrics", kind=SupplierKind.INTERNATIONAL):
        return Supplier.objects.create(
            name=name, country="China" if kind == SupplierKind.INTERNATIONAL else "Bangladesh",
            kind=kind,
        )

    def make_order(
        self,
        reference,
        status=OrderStatus.PLACED,
        kind=OrderKind.IMPORT,
        region="",
        supplier=None,
    ):
        return SupplyOrder.objects.create(
            reference=reference,
            supplier=supplier or self.make_supplier(),
            kind=kind,
            region=region,
            status=status,
            amount=Decimal("0.00"),
        )

    def add_item(self, order, quantity, unit_price, stock_item=None, description="Item"):
        return SupplyOrderItem.objects.create(
            order=order,
            stock_item=stock_item,
            description=description,
            quantity=quantity,
            unit_price=Decimal(str(unit_price)),
        )

    def make_stock_item(self, sku="DEN-001", quantity=5, **kwargs):
        return StockItem.objects.create(
            name="Blue Denim", sku=sku, quantity=quantity, reorder_level=10, **kwargs
        )

    # -- receive_order -----------------------------------------------------

    def test_receive_order_increments_stock_and_posts_ledger_entry(self):
        user = self.make_user()
        supplier = self.make_supplier()
        item = self.make_stock_item(quantity=5)
        order = self.make_order(
            "IMP-2026-001", status=OrderStatus.IN_TRANSIT, supplier=supplier
        )
        self.add_item(order, 10, "100.00", stock_item=item)

        returned = receive_order(order.pk, user=user)

        self.assertEqual(returned.pk, order.pk)
        order.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(item.quantity, 15)

        movement = item.movements.get()
        self.assertEqual(movement.change, 10)
        self.assertIn(order.reference, movement.reason)
        self.assertEqual(movement.user, user)

        ledger = LedgerEntry.objects.get()
        self.assertEqual(ledger.type, FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(ledger.amount, Decimal("1000.00"))
        self.assertEqual(ledger.counterparty, supplier.name)
        self.assertIn(order.reference, ledger.description)
        self.assertEqual(ledger.user, user)

    def test_receive_order_twice_does_not_double_apply(self):
        item = self.make_stock_item(quantity=5)
        order = self.make_order("IMP-2026-001", status=OrderStatus.IN_TRANSIT)
        self.add_item(order, 10, "100.00", stock_item=item)

        receive_order(order.pk)
        with self.assertRaisesMessage(ValidationError, "Order already delivered"):
            receive_order(order.pk)

        item.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(item.quantity, 15)
        self.assertEqual(item.movements.count(), 1)
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_receive_order_rejects_draft(self):
        item = self.make_stock_item(quantity=5)
        order = self.make_order("IMP-2026-001", status=OrderStatus.DRAFT)
        self.add_item(order, 10, "100.00", stock_item=item)

        with self.assertRaises(ValidationError):
            receive_order(order.pk)

        item.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DRAFT)
        self.assertEqual(item.quantity, 5)
        self.assertEqual(item.movements.count(), 0)
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_receive_order_accepts_placed_local_vendor(self):
        supplier = self.make_supplier("Dhaka Textiles", SupplierKind.LOCAL_VENDOR)
        item = self.make_stock_item(quantity=1)
        order = self.make_order(
            "LOC-2026-001",
            status=OrderStatus.PLACED,
            kind=OrderKind.LOCAL_VENDOR,
            region="Dhaka",
            supplier=supplier,
        )
        self.add_item(order, 4, "50.00", stock_item=item)

        receive_order(order.pk)

        order.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(item.quantity, 5)

    def test_receive_order_rejects_placed_import(self):
        order = self.make_order("IMP-2026-001", status=OrderStatus.PLACED)
        self.add_item(order, 1, "10.00", stock_item=self.make_stock_item())

        with self.assertRaises(ValidationError):
            receive_order(order.pk)

    def test_receive_order_creates_stock_item_for_new_product(self):
        order = self.make_order("IMP-2026-001", status=OrderStatus.IN_TRANSIT)
        line = self.add_item(
            order, 7, "50.00", stock_item=None, description="Silk Scarf"
        )

        receive_order(order.pk)

        stock_item = StockItem.objects.get(name="Silk Scarf")
        self.assertEqual(stock_item.quantity, 7)
        self.assertTrue(stock_item.sku.startswith(order.reference))
        line.refresh_from_db()
        self.assertEqual(line.stock_item_id, stock_item.pk)
        self.assertEqual(stock_item.movements.count(), 1)
        self.assertEqual(LedgerEntry.objects.get().amount, Decimal("350.00"))

    def test_receive_order_logs_one_movement_per_item(self):
        first = self.make_stock_item(sku="DEN-001", quantity=0)
        second = self.make_stock_item(sku="THR-001", quantity=0)
        order = self.make_order("IMP-2026-001", status=OrderStatus.AT_CUSTOMS)
        self.add_item(order, 3, "250.50", stock_item=first)
        self.add_item(order, 2, "100.00", stock_item=second)

        receive_order(order.pk)

        self.assertEqual(first.movements.count(), 1)
        self.assertEqual(second.movements.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.get().amount, Decimal("951.50"))

    # -- tracking wrappers -------------------------------------------------

    def test_track_incoming_and_region_filter(self):
        dhaka = self.make_order(
            "IMP-2026-001", status=OrderStatus.IN_TRANSIT, region="Dhaka"
        )
        customs = self.make_order(
            "IMP-2026-002", status=OrderStatus.AT_CUSTOMS, region="Chattogram"
        )
        dhaka_customs = self.make_order(
            "IMP-2026-003", status=OrderStatus.AT_CUSTOMS, region="Dhaka"
        )
        self.make_order("IMP-2026-004", status=OrderStatus.DELIVERED, region="Dhaka")

        self.assertCountEqual(track_incoming(), [dhaka, customs, dhaka_customs])
        self.assertCountEqual(track_incoming(region="dhaka"), [dhaka, dhaka_customs])

    def test_track_pending(self):
        pending = self.make_order("IMP-2026-001", status=OrderStatus.PLACED)
        self.make_order("IMP-2026-002", status=OrderStatus.DRAFT)
        self.make_order("IMP-2026-003", status=OrderStatus.IN_TRANSIT)

        self.assertCountEqual(track_pending(), [pending])

    def test_track_area_order(self):
        dhaka = self.make_order(
            "LOC-2026-001",
            status=OrderStatus.PLACED,
            kind=OrderKind.LOCAL_VENDOR,
            region="Dhaka",
        )
        self.make_order(
            "LOC-2026-002",
            status=OrderStatus.PLACED,
            kind=OrderKind.LOCAL_VENDOR,
            region="Sylhet",
        )

        self.assertCountEqual(track_area_order("DHAKA"), [dhaka])

    def test_monitor_stock_returns_active_orders_touching_low_stock(self):
        low = self.make_stock_item(sku="LOW", quantity=2)
        active = self.make_order("IMP-2026-001", status=OrderStatus.PLACED)
        self.add_item(active, 50, "10.00", stock_item=low)
        delivered = self.make_order("IMP-2026-002", status=OrderStatus.DELIVERED)
        self.add_item(delivered, 50, "10.00", stock_item=low)

        self.assertCountEqual(monitor_stock(), [active])

    # -- create_order ------------------------------------------------------

    def test_create_order_generates_reference_and_rolls_up_amount(self):
        supplier = self.make_supplier()
        item = self.make_stock_item()

        order = create_order(
            supplier.pk,
            [
                {
                    "stock_item": item,
                    "description": item.name,
                    "quantity": 3,
                    "unit_price": "250.50",
                },
                {"description": "New product", "quantity": 2, "unit_price": "100.00"},
            ],
            kind=OrderKind.IMPORT,
            region="",
            expected_date=None,
        )

        year = timezone.localdate().year
        self.assertEqual(order.reference, f"IMP-{year}-001")
        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertEqual(order.amount, Decimal("951.50"))
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.items.filter(stock_item=item).count(), 1)
        self.assertEqual(order.supplier, supplier)

    def test_create_order_uses_local_vendor_prefix_and_increments(self):
        supplier = self.make_supplier("Dhaka Textiles", SupplierKind.LOCAL_VENDOR)
        items = [{"description": "Cotton roll", "quantity": 1, "unit_price": "10.00"}]
        year = timezone.localdate().year

        first = create_order(
            supplier.pk, items, kind=OrderKind.LOCAL_VENDOR, region="Dhaka"
        )
        second = create_order(
            supplier.pk, items, kind=OrderKind.LOCAL_VENDOR, region="Dhaka"
        )

        self.assertEqual(first.reference, f"LOC-{year}-001")
        self.assertEqual(second.reference, f"LOC-{year}-002")
        self.assertEqual(first.region, "Dhaka")

    def test_create_order_rejects_empty_items(self):
        supplier = self.make_supplier()

        with self.assertRaises(ValidationError):
            create_order(supplier.pk, [], kind=OrderKind.IMPORT)