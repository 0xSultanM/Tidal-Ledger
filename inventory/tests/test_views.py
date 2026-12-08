"""View tests for the inventory screens (WP-2.1).

Covers the M1/M2/M3 acceptance list: list filters compose, CSV export honours
the same filters, low-stock rows carry the amber class + dot/text badge, adjust
goes through ``inventory.services.update_stock`` only, the role matrix holds,
and the list query budget stays under 15 queries with 50 rows.
"""

import csv
import io
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.tests.base import RoleTestCase
from inventory.models import StockItem, StockMovement, StockStatus
from inventory.services import update_stock
from supplychain.models import Supplier, SupplierKind


class InventoryViewTestCase(RoleTestCase):
    """Shared fixtures: a manager session, suppliers and deterministic products."""

    def setUp(self):
        super().setUp()
        self.import_supplier = Supplier.objects.create(
            name="Shenzhen Textiles",
            kind=SupplierKind.INTERNATIONAL,
            country="China",
        )
        self.local_supplier = Supplier.objects.create(
            name="Dhaka Wholesale",
            kind=SupplierKind.LOCAL_VENDOR,
        )
        self.login_as("MANAGER")

    def make_item(self, **kwargs):
        defaults = {
            "name": "Blue Denim",
            "sku": "DEN-001",
            "quantity": 40,
            "reorder_level": 10,
            "location": "Dhaka Warehouse",
            "supplier": self.local_supplier,
        }
        defaults.update(kwargs)
        return StockItem.objects.create(**defaults)

    def list_url(self):
        return reverse("inventory:stock_list")


class StockListTests(InventoryViewTestCase):
    def test_list_returns_200_and_renders_table(self):
        item = self.make_item()
        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/stock_list.html")
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, item.name)
        self.assertContains(response, item.sku)
        self.assertContains(response, "New product")

    def test_search_filters_name_and_sku(self):
        self.make_item(name="Blue Denim", sku="DEN-001")
        self.make_item(name="Red Shirt", sku="SH-001", quantity=50)

        by_name = self.client.get(self.list_url(), {"q": "denim"})
        self.assertContains(by_name, "Blue Denim")
        self.assertNotContains(by_name, "Red Shirt")

        by_sku = self.client.get(self.list_url(), {"q": "SH-001"})
        self.assertContains(by_sku, "Red Shirt")
        self.assertNotContains(by_sku, "Blue Denim")

    def test_status_filter(self):
        self.make_item(name="Plenty", sku="PLENTY", quantity=50)
        self.make_item(name="Gone", sku="GONE", quantity=0)

        response = self.client.get(self.list_url(), {"status": StockStatus.OUT_OF_STOCK})

        self.assertContains(response, "Gone")
        self.assertNotContains(response, "Plenty")

    def test_location_filter_is_text_match(self):
        self.make_item(name="Dhaka Item", sku="DHK-1", location="Dhaka Warehouse")
        self.make_item(name="Ctg Item", sku="CTG-1", location="Chattogram Hub")

        response = self.client.get(self.list_url(), {"location": "dhaka"})

        self.assertContains(response, "Dhaka Item")
        self.assertNotContains(response, "Ctg Item")

    def test_import_vs_local_supplier_filter(self):
        self.make_item(
            name="Imported Jacket",
            sku="IMP-1",
            supplier=self.import_supplier,
        )
        self.make_item(
            name="Local Panjabi",
            sku="LOC-1",
            supplier=self.local_supplier,
        )

        imports = self.client.get(self.list_url(), {"source": "import"})
        self.assertContains(imports, "Imported Jacket")
        self.assertNotContains(imports, "Local Panjabi")

        local = self.client.get(self.list_url(), {"source": "local"})
        self.assertContains(local, "Local Panjabi")
        self.assertNotContains(local, "Imported Jacket")

    def test_low_stock_row_gets_amber_class_and_dot_text_badge(self):
        item = self.make_item(quantity=4, reorder_level=10)
        response = self.client.get(self.list_url())

        self.assertEqual(item.status, StockStatus.LOW_STOCK)
        self.assertContains(response, 'class="is-low-stock"')
        self.assertContains(response, "Low Stock")

    def test_list_paginates_25_per_page(self):
        StockItem.objects.bulk_create(
            [
                StockItem(name=f"Bulk {n:02d}", sku=f"BULK-{n:03d}", quantity=20)
                for n in range(30)
            ]
        )
        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["items"]), 25)
        self.assertEqual(response.context["page_obj"].paginator.num_pages, 2)

    def test_empty_result_renders_empty_state(self):
        response = self.client.get(self.list_url(), {"q": "does-not-exist"})

        self.assertContains(response, "empty-state")
        self.assertContains(response, "No stock matches these filters")

    def test_list_query_budget_with_50_items(self):
        StockItem.objects.bulk_create(
            [
                StockItem(
                    name=f"Budget item {n:02d}",
                    sku=f"BUD-{n:03d}",
                    quantity=20,
                    reorder_level=5,
                    location="Dhaka Warehouse",
                    supplier=self.local_supplier,
                )
                for n in range(50)
            ]
        )
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.list_url())
        self.assertLessEqual(
            len(queries), 15, msg=f"list used {len(queries)} queries"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].paginator.count, 50)


class StockExportTests(InventoryViewTestCase):
    def parse_csv(self, response):
        payload = b"".join(response.streaming_content).decode("utf-8-sig")
        return list(csv.reader(io.StringIO(payload)))

    def test_export_streams_header_and_rows(self):
        self.make_item(name="Blue Denim", sku="DEN-001")
        response = self.client.get(reverse("inventory:stock_export"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/csv"))
        rows = self.parse_csv(response)
        self.assertEqual(rows[0][:3], ["name", "sku", "quantity"])
        self.assertEqual(rows[1][0], "Blue Denim")
        self.assertEqual(rows[1][1], "DEN-001")

    def test_export_honours_status_and_location_filters(self):
        self.make_item(
            name="Low Dhaka",
            sku="LOW-DHK",
            quantity=3,
            reorder_level=10,
            location="Dhaka Warehouse",
        )
        self.make_item(
            name="Low Ctg",
            sku="LOW-CTG",
            quantity=2,
            reorder_level=10,
            location="Chattogram Hub",
        )
        self.make_item(
            name="Plenty Dhaka",
            sku="OK-DHK",
            quantity=90,
            location="Dhaka Warehouse",
        )

        response = self.client.get(
            reverse("inventory:stock_export"),
            {"status": StockStatus.LOW_STOCK, "location": "Dhaka"},
        )
        rows = self.parse_csv(response)

        self.assertEqual(len(rows), 2)  # header + one matching row
        self.assertEqual(rows[1][1], "LOW-DHK")

    def test_export_honours_search_and_supplier_kind(self):
        self.make_item(
            name="Imported Jacket",
            sku="IMP-1",
            supplier=self.import_supplier,
        )
        self.make_item(
            name="Imported Scarf",
            sku="IMP-2",
            supplier=self.import_supplier,
        )
        self.make_item(
            name="Local Panjabi",
            sku="LOC-1",
            supplier=self.local_supplier,
        )

        response = self.client.get(
            reverse("inventory:stock_export"),
            {"q": "jacket", "supplier_kind": "INTERNATIONAL"},
        )
        rows = self.parse_csv(response)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "IMP-1")


class StockDetailTests(InventoryViewTestCase):
    def test_detail_renders_facts_and_movement_history(self):
        item = self.make_item(quantity=40)
        update_stock(item.pk, -5, reason="Showroom issue", user=self.manager)

        response = self.client.get(
            reverse("inventory:stock_detail", args=[item.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, item.name)
        self.assertContains(response, "Showroom issue")
        self.assertContains(response, self.manager.name)
        self.assertContains(response, "Movement history")
        self.assertContains(response, 'data-label="Change"')

    def test_adjust_post_calls_service_and_shows_toast(self):
        item = self.make_item(quantity=40)
        with patch("inventory.views_stock.update_stock") as mocked:
            response = self.client.post(
                reverse("inventory:stock_adjust", args=[item.pk]),
                {"delta": "7", "reason": "Stock count"},
                follow=True,
            )

        mocked.assert_called_once_with(
            item.pk, 7, reason="Stock count", user=self.manager
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "adjusted by +7")

    def test_adjust_post_persists_through_service(self):
        item = self.make_item(quantity=40)

        response = self.client.post(
            reverse("inventory:stock_adjust", args=[item.pk]),
            {"delta": "-15", "reason": "Showroom issue"},
        )

        item.refresh_from_db()
        self.assertRedirects(
            response, reverse("inventory:stock_detail", args=[item.pk])
        )
        self.assertEqual(item.quantity, 25)
        movement = item.movements.get()
        self.assertEqual(movement.change, -15)
        self.assertEqual(movement.reason, "Showroom issue")
        self.assertEqual(movement.user, self.manager)

    def test_adjust_rejects_negative_result_without_writing(self):
        item = self.make_item(quantity=3)

        response = self.client.post(
            reverse("inventory:stock_adjust", args=[item.pk]),
            {"delta": "-5", "reason": "Bad issue"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cannot reduce")
        item.refresh_from_db()
        self.assertEqual(item.quantity, 3)
        self.assertEqual(item.movements.count(), 0)

    def test_adjust_requires_a_reason(self):
        item = self.make_item(quantity=10)

        response = self.client.post(
            reverse("inventory:stock_adjust", args=[item.pk]),
            {"delta": "5", "reason": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required.")
        item.refresh_from_db()
        self.assertEqual(item.quantity, 10)
        self.assertFalse(StockMovement.objects.filter(stock=item).exists())

    def test_adjust_rejects_zero_delta(self):
        item = self.make_item(quantity=10)

        response = self.client.post(
            reverse("inventory:stock_adjust", args=[item.pk]),
            {"delta": "0", "reason": "No-op"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "non-zero change")
        self.assertFalse(StockMovement.objects.filter(stock=item).exists())

    def test_missing_detail_redirects_to_list(self):
        response = self.client.get(reverse("inventory:stock_detail", args=[9999]))
        self.assertRedirects(response, self.list_url())


class StockCreateTests(InventoryViewTestCase):
    def valid_payload(self, **overrides):
        payload = {
            "name": "New Panjabi",
            "sku": "NEW-001",
            "quantity": "30",
            "reorder_level": "10",
            "location": "Dhaka Warehouse",
            "supplier": self.local_supplier.pk,
            "status": StockStatus.IN_STOCK,
        }
        payload.update(overrides)
        return payload

    def test_create_product_logs_opening_movement(self):
        response = self.client.post(
            reverse("inventory:stock_create"), self.valid_payload()
        )

        item = StockItem.objects.get(sku="NEW-001")
        self.assertRedirects(
            response, reverse("inventory:stock_detail", args=[item.pk])
        )
        self.assertEqual(item.quantity, 30)
        self.assertEqual(item.status, StockStatus.IN_STOCK)
        movement = item.movements.get()
        self.assertEqual(movement.change, 30)
        self.assertEqual(movement.reason, "Opening stock")
        self.assertEqual(movement.user, self.manager)

    def test_create_rejects_duplicate_sku(self):
        self.make_item(sku="NEW-001")

        response = self.client.post(
            reverse("inventory:stock_create"), self.valid_payload()
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertEqual(StockItem.objects.filter(sku="NEW-001").count(), 1)

    def test_create_preserves_manual_incoming_status(self):
        response = self.client.post(
            reverse("inventory:stock_create"),
            self.valid_payload(
                sku="INC-001",
                name="Incoming Coat",
                quantity="12",
                status=StockStatus.INCOMING,
            ),
        )

        item = StockItem.objects.get(sku="INC-001")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(item.quantity, 12)
        self.assertEqual(item.status, StockStatus.INCOMING)


class StockPermissionTests(InventoryViewTestCase):
    def test_stock_list_role_matrix(self):
        self.assert_role_matrix(
            self.list_url(), allowed=["MANAGER", "HR_FINANCE"]
        )

    def test_support_and_marketing_are_forbidden(self):
        for role in ("SUPPORT", "MARKETING", "CUSTOMER"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(
                    self.client.get(self.list_url()).status_code, 403
                )

    def test_create_and_adjust_are_manager_only(self):
        item = self.make_item()
        self.login_as("HR_FINANCE")
        self.assertEqual(
            self.client.get(reverse("inventory:stock_create")).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                reverse("inventory:stock_adjust", args=[item.pk]),
                {"delta": "5", "reason": "Not allowed"},
            ).status_code,
            403,
        )


class StockReportTests(InventoryViewTestCase):
    def test_report_lists_locations_with_totals(self):
        self.make_item(
            name="Dhaka Denim",
            sku="DHK-1",
            quantity=40,
            location="Dhaka Warehouse",
        )
        self.make_item(
            name="Ctg Denim",
            sku="CTG-1",
            quantity=30,
            location="Chattogram Hub",
        )

        response = self.client.get(reverse("inventory:stock_report"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/stock_report.html")
        self.assertContains(response, "Dhaka Warehouse")
        self.assertContains(response, "Chattogram Hub")
        self.assertContains(response, "Grand total")
        self.assertContains(response, "70 units")

    def test_report_prints_nav_hidden_stylesheet(self):
        self.make_item()
        response = self.client.get(reverse("inventory:stock_report"))
        self.assertContains(response, "css/apps/inventory.css")

    def test_import_shortcut_opens_the_shared_engine(self):
        response = self.client.get(reverse("inventory:stock_import"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/import_upload.html")
        self.assertContains(response, "/import/stock/")