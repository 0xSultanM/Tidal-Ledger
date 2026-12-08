"""WP-5.7 (W16) — receive retry and supplier CSV upsert regressions.

Two audits from WP-5.7 live here:

* **double-receive** — a replayed receive POST (and a direct service retry)
  must leave stock, stock movements and the purchase ledger at exactly one
  application;
* **CSV duplicate upserts** — importing the same ``suppliers.csv`` twice must
  update by name and keep the supplier row count stable.
"""

from __future__ import annotations

import io
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from core.csvio import commit_rows, read_csv, validate_headers, validate_rows
from core.importers import get_spec
from core.tests.base import RoleTestCase
from finance.models import FinanceType, LedgerEntry
from inventory.models import StockItem
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplyOrder,
    SupplyOrderItem,
)
from supplychain.services import receive_order


class DoubleReceiveTests(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("MANAGER")
        self.supplier = Supplier.objects.create(name="Shenzhen Fabrics")
        self.stock = StockItem.objects.create(
            name="Blue Denim",
            sku="DEN-001",
            quantity=1,
            reorder_level=10,
        )
        self.order = SupplyOrder.objects.create(
            reference="IMP-2026-001",
            supplier=self.supplier,
            kind=OrderKind.IMPORT,
            status=OrderStatus.IN_TRANSIT,
            amount=Decimal("0.00"),
        )
        SupplyOrderItem.objects.create(
            order=self.order,
            stock_item=self.stock,
            description="Blue Denim",
            quantity=7,
            unit_price=Decimal("15.01"),
        )

    def test_view_and_service_replay_apply_stock_and_ledger_once(self):
        receive_url = reverse(
            "supplychain:order_receive", kwargs={"pk": self.order.pk}
        )

        first = self.client.post(receive_url)
        second = self.client.post(receive_url)
        self.assertEqual((first.status_code, second.status_code), (302, 302))

        self.stock.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.stock.quantity, 8)
        self.assertEqual(self.stock.movements.count(), 1)
        self.assertEqual(self.order.status, OrderStatus.DELIVERED)
        ledger = LedgerEntry.objects.filter(type=FinanceType.PURCHASE_PAYMENT)
        self.assertEqual(ledger.count(), 1)
        self.assertEqual(ledger.get().amount, Decimal("105.07"))

        with self.assertRaises(ValidationError):
            receive_order(self.order.pk)

        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, 8)
        self.assertEqual(self.stock.movements.count(), 1)
        self.assertEqual(ledger.count(), 1)


class SupplierCsvUpsertTests(TestCase):
    def setUp(self):
        self.content = (
            settings.BASE_DIR / "data" / "csv" / "suppliers.csv"
        ).read_bytes()
        self.spec = get_spec("suppliers")

    def _import(self):
        headers, rows, _encoding = read_csv(io.BytesIO(self.content))
        self.assertEqual(validate_headers(self.spec, headers), [])
        results = validate_rows(self.spec, rows)
        self.assertTrue(all(result.is_valid for result in results))
        return commit_rows(self.spec, results)

    def test_same_supplier_file_twice_updates_and_keeps_row_counts(self):
        first = self._import()
        self.assertEqual((first.created, first.updated), (3, 0))
        self.assertEqual(Supplier.objects.count(), 3)

        second = self._import()
        self.assertEqual((second.created, second.updated), (0, 3))
        self.assertEqual(Supplier.objects.count(), 3)
        self.assertEqual(
            Supplier.objects.filter(name="Shenzhen Guanghua Electronics Co.").count(),
            1,
        )
        self.assertEqual(
            Supplier.objects.get(
                name="Shenzhen Guanghua Electronics Co."
            ).contact_person,
            "Li Wei",
        )