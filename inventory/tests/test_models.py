"""Model tests for inventory (WP-1.2)."""

from django.contrib.auth import get_user_model
from django.test import TestCase

from inventory.models import StockItem, StockMovement, StockStatus


class StockItemStatusTests(TestCase):
    def make_item(self, **kwargs):
        defaults = {
            "name": "Blue Denim",
            "sku": "DEN-001",
            "quantity": 100,
            "reorder_level": 10,
            "location": "Dhaka Warehouse",
        }
        defaults.update(kwargs)
        return StockItem.objects.create(**defaults)

    def test_set_status_zero_is_out_of_stock(self):
        item = self.make_item(quantity=0, status=StockStatus.IN_STOCK)
        item.set_status()
        self.assertEqual(item.status, StockStatus.OUT_OF_STOCK)

    def test_set_status_at_reorder_level_is_low_stock(self):
        item = self.make_item(quantity=10)
        item.set_status()
        self.assertEqual(item.status, StockStatus.LOW_STOCK)

    def test_set_status_above_reorder_level_is_in_stock(self):
        item = self.make_item(quantity=11)
        item.set_status()
        self.assertEqual(item.status, StockStatus.IN_STOCK)

    def test_incoming_status_is_never_auto_overwritten(self):
        item = self.make_item(quantity=0, status=StockStatus.INCOMING)
        self.assertEqual(item.status, StockStatus.INCOMING)
        item.quantity = 50
        item.set_status()
        self.assertEqual(item.status, StockStatus.INCOMING)

    def test_discontinued_status_is_never_auto_overwritten(self):
        item = self.make_item(quantity=50, status=StockStatus.DISCONTINUED)
        item.quantity = 0
        item.set_status()
        self.assertEqual(item.status, StockStatus.DISCONTINUED)

    def test_check_availability(self):
        self.assertTrue(self.make_item(quantity=5).check_availability())
        self.assertFalse(self.make_item(sku="DEN-002", quantity=0).check_availability())
        self.assertFalse(
            self.make_item(
                sku="DEN-003", quantity=5, status=StockStatus.DISCONTINUED
            ).check_availability()
        )

    def test_update_stock_logs_movement_and_recomputes_status(self):
        user = get_user_model().objects.create_user(
            email="manager@example.com", name="Manager", password="strong-pass-123"
        )
        item = self.make_item(quantity=100)
        movement = item.update_stock(-95, reason="Showroom issue", user=user)

        item.refresh_from_db()
        self.assertEqual(item.quantity, 5)
        self.assertEqual(item.status, StockStatus.LOW_STOCK)
        self.assertIsInstance(movement, StockMovement)
        self.assertEqual(movement.change, -95)
        self.assertEqual(movement.reason, "Showroom issue")
        self.assertEqual(movement.user, user)
        self.assertEqual(item.movements.count(), 1)

    def test_update_stock_rejects_negative_quantity(self):
        item = self.make_item(quantity=5)
        with self.assertRaises(ValueError):
            item.update_stock(-6, reason="Bad issue")
        item.refresh_from_db()
        self.assertEqual(item.quantity, 5)
        self.assertEqual(item.movements.count(), 0)

    def test_stock_report_counts_every_status(self):
        self.make_item(sku="A", quantity=100)  # IN_STOCK
        self.make_item(sku="B", quantity=5)  # LOW_STOCK
        self.make_item(sku="C", quantity=0)  # OUT_OF_STOCK
        self.make_item(sku="D", quantity=0, status=StockStatus.INCOMING)
        self.make_item(sku="E", quantity=5, status=StockStatus.DISCONTINUED)

        report = StockItem.stock_report()
        self.assertEqual(set(report), {s.value for s in StockStatus})
        self.assertEqual(report[StockStatus.IN_STOCK], 1)
        self.assertEqual(report[StockStatus.LOW_STOCK], 1)
        self.assertEqual(report[StockStatus.OUT_OF_STOCK], 1)
        self.assertEqual(report[StockStatus.INCOMING], 1)
        self.assertEqual(report[StockStatus.DISCONTINUED], 1)

    def test_timestamps_are_set(self):
        item = self.make_item()
        self.assertIsNotNone(item.created_at)
        self.assertIsNotNone(item.updated_at)