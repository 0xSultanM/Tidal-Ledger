"""WP-5.7 (W16) — stock CSV re-import is an upsert, not a duplicate create.

The shared importer is keyed by ``sku``. Importing the same ``stock.csv`` twice
must update the three existing rows and leave the row count, quantities and
movement trail unchanged. This regression lives in ``inventory`` (WP-5.7's
bounded file list) and exercises the real sample file through the shared
``core.csvio`` engine.
"""

from __future__ import annotations

import io

from django.conf import settings
from django.test import TestCase

from core.csvio import commit_rows, read_csv, validate_headers, validate_rows
from core.importers import get_spec
from inventory.models import StockItem
from supplychain.models import Supplier, SupplierKind


class StockCsvUpsertTests(TestCase):
    def setUp(self):
        for name, kind in (
            ("Shenzhen Guanghua Electronics Co.", SupplierKind.INTERNATIONAL),
            ("Guangzhou Textile Group", SupplierKind.INTERNATIONAL),
            ("Chattogram Trading House", SupplierKind.LOCAL_VENDOR),
        ):
            Supplier.objects.create(name=name, kind=kind)

        self.content = (
            settings.BASE_DIR / "data" / "csv" / "stock.csv"
        ).read_bytes()
        self.spec = get_spec("stock")

    def _import(self):
        headers, rows, _encoding = read_csv(io.BytesIO(self.content))
        self.assertEqual(validate_headers(self.spec, headers), [])
        results = validate_rows(self.spec, rows)
        self.assertTrue(all(result.is_valid for result in results))
        return commit_rows(self.spec, results)

    def test_same_stock_file_twice_updates_and_keeps_row_counts(self):
        first = self._import()
        self.assertEqual((first.created, first.updated), (3, 0))
        self.assertEqual(StockItem.objects.count(), 3)
        self.assertEqual(StockItem.objects.get(sku="EG-001").quantity, 180)

        second = self._import()
        self.assertEqual((second.created, second.updated), (0, 3))
        self.assertEqual(StockItem.objects.count(), 3)
        self.assertEqual(
            StockItem.objects.filter(sku="EG-001").count(), 1
        )
        self.assertEqual(StockItem.objects.get(sku="EG-001").quantity, 180)
        self.assertEqual(StockItem.objects.get(sku="EG-001").name, "LED Panel Light 40W")
        self.assertEqual(StockItem.objects.get(sku="EG-001").movements.count(), 0)