"""Service tests for inventory (WP-1.7)."""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from inventory.models import StockItem, StockStatus
from inventory.services import check_availability, reorder_candidates, update_stock


class InventoryServiceTests(TestCase):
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

    def make_user(self):
        return get_user_model().objects.create_user(
            email="manager@example.com", name="Manager", password="strong-pass-123"
        )

    def test_update_stock_increments_and_logs_movement(self):
        user = self.make_user()
        item = self.make_item(quantity=100)

        movement = update_stock(item.pk, 25, reason="Import receipt", user=user)

        item.refresh_from_db()
        self.assertEqual(item.quantity, 125)
        self.assertEqual(item.status, StockStatus.IN_STOCK)
        self.assertEqual(movement.stock_id, item.pk)
        self.assertEqual(movement.change, 25)
        self.assertEqual(movement.reason, "Import receipt")
        self.assertEqual(movement.user, user)

    def test_update_stock_recomputes_status_downwards(self):
        item = self.make_item(quantity=20)

        update_stock(item.pk, -15, reason="Showroom issue")

        item.refresh_from_db()
        self.assertEqual(item.quantity, 5)
        self.assertEqual(item.status, StockStatus.LOW_STOCK)

    def test_update_stock_rejects_negative_result_without_writing(self):
        item = self.make_item(quantity=5)

        with self.assertRaises(ValidationError):
            update_stock(item.pk, -6, reason="Bad issue")

        item.refresh_from_db()
        self.assertEqual(item.quantity, 5)
        self.assertEqual(item.movements.count(), 0)

    def test_check_availability_respects_quantity_and_status(self):
        in_stock = self.make_item(sku="A", quantity=10)
        discontinued = self.make_item(
            sku="B", quantity=10, status=StockStatus.DISCONTINUED
        )

        self.assertTrue(check_availability(in_stock.pk, 10))
        self.assertFalse(check_availability(in_stock.pk, 11))
        self.assertFalse(check_availability(discontinued.pk, 1))

    def test_reorder_candidates_ordered_by_shortfall(self):
        small = self.make_item(sku="SMALL", quantity=0, reorder_level=10)  # 10
        medium = self.make_item(sku="MEDIUM", quantity=5, reorder_level=10)  # 5
        large = self.make_item(sku="LARGE", quantity=8, reorder_level=20)  # 12
        self.make_item(sku="HEALTHY", quantity=50, reorder_level=10)
        self.make_item(
            sku="GONE",
            quantity=0,
            reorder_level=10,
            status=StockStatus.DISCONTINUED,
        )

        candidates = list(reorder_candidates())

        self.assertEqual([row.sku for row in candidates], ["LARGE", "SMALL", "MEDIUM"])
        self.assertEqual(candidates[0].shortfall, 12)