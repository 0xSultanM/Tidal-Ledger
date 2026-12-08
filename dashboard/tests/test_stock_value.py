"""Stock valuation regression (dashboard summary).

The schema has no per-item cost column, so ``summary()["stock_value"]`` is a
documented approximation: quantity × the unit price of the newest supply-order
line for that item, zero when no purchase history exists.
"""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import Role, User
from dashboard.services import summary
from inventory.models import StockItem
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplierKind,
    SupplyOrder,
    SupplyOrderItem,
)


class StockValueTests(TestCase):
    def setUp(self):
        User.objects.create_user(
            email="owner@test.local",
            name="Owner",
            password="testpass123",
            role=Role.MANAGER,
        )
        self.supplier = Supplier.objects.create(
            name="Shenzhen Source Ltd", kind=SupplierKind.INTERNATIONAL
        )

    def make_item(self, sku, quantity):
        return StockItem.objects.create(
            name=f"Item {sku}",
            sku=sku,
            quantity=quantity,
            reorder_level=2,
            location="Dhaka",
        )

    def make_order(self, reference, order_date, item, unit_price):
        order = SupplyOrder.objects.create(
            reference=reference,
            supplier=self.supplier,
            kind=OrderKind.IMPORT,
            region="Dhaka",
            order_date=order_date,
            amount=Decimal("0.00"),
            status=OrderStatus.DELIVERED,
        )
        SupplyOrderItem.objects.create(
            order=order,
            stock_item=item,
            description=f"Line for {item.sku}",
            quantity=1,
            unit_price=unit_price,
        )
        return order

    def test_value_uses_newest_purchase_price(self):
        item = self.make_item("SV-001", quantity=10)
        self.make_order("IMP-2026-001", date(2026, 1, 5), item, Decimal("10.00"))
        self.make_order("IMP-2026-002", date(2026, 2, 5), item, Decimal("12.50"))

        self.assertEqual(summary(Role.MANAGER)["stock_value"], Decimal("125.00"))

    def test_items_without_purchase_history_count_zero(self):
        self.make_item("SV-002", quantity=7)
        self.assertEqual(summary(Role.MANAGER)["stock_value"], Decimal("0.00"))