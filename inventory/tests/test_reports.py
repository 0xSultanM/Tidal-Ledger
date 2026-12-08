"""WP-2.11 acceptance tests: needs-import list, movement history, report/CSV.

Pins the M4/FR 1.2 rules (low stock minus open orders, order deep links), the
movement-history filters, the printable per-location report, CSV/on-screen
parity, the 403 matrix and the query budget.
"""

import csv
import io
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from inventory.models import StockItem, StockMovement, StockStatus
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplierKind,
    SupplyOrder,
    SupplyOrderItem,
)


class ReportsTestCase(RoleTestCase):
    """Shared fixtures: suppliers, a manager session and order/movement helpers."""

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
        self._order_seq = 0
        self.login_as("MANAGER")

    def make_item(self, **kwargs):
        defaults = {
            "name": "Blue Denim",
            "sku": "DEN-001",
            "quantity": 3,
            "reorder_level": 10,
            "location": "Dhaka Warehouse",
            "supplier": self.local_supplier,
        }
        defaults.update(kwargs)
        return StockItem.objects.create(**defaults)

    def make_order(self, item, status=OrderStatus.PLACED, quantity=5):
        self._order_seq += 1
        order = SupplyOrder.objects.create(
            reference=f"IMP-T-{self._order_seq:03d}",
            supplier=self.import_supplier,
            kind=OrderKind.IMPORT,
            status=status,
            amount=0,
        )
        SupplyOrderItem.objects.create(
            order=order,
            stock_item=item,
            description=item.name,
            quantity=quantity,
            unit_price="10.00",
        )
        return order

    def make_movement(self, item, change, *, reason="", user=None, days_ago=0):
        movement = StockMovement.objects.create(
            stock=item,
            change=change,
            reason=reason,
            user=user,
        )
        if days_ago:
            StockMovement.objects.filter(pk=movement.pk).update(
                created_at=timezone.now() - timedelta(days=days_ago)
            )
        return movement

    def needs_url(self):
        return reverse("inventory:stock_needs_import")

    def movements_url(self):
        return reverse("inventory:stock_movements")


class NeedsImportTests(ReportsTestCase):
    def test_low_item_without_open_order_is_listed(self):
        item = self.make_item(quantity=3, reorder_level=10)

        response = self.client.get(self.needs_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/stock_needs_import.html")
        self.assertContains(response, item.name)
        self.assertContains(response, item.sku)
        row = response.context["items"][0]
        self.assertEqual(row.shortfall, 7)
        self.assertEqual(row.suggested_qty, 7)

    def test_healthy_item_is_not_listed(self):
        self.make_item(name="Plenty", sku="PLENTY", quantity=40, reorder_level=10)

        response = self.client.get(self.needs_url())

        self.assertEqual(response.context["total_count"], 0)
        self.assertNotContains(response, "Plenty")

    def test_item_covered_by_open_order_is_excluded(self):
        for status in (
            OrderStatus.PLACED,
            OrderStatus.IN_TRANSIT,
            OrderStatus.AT_CUSTOMS,
        ):
            with self.subTest(status=status):
                item = self.make_item(
                    name=f"Covered {status}",
                    sku=f"COV-{status}",
                    quantity=2,
                    reorder_level=10,
                )
                self.make_order(item, status=status)

                response = self.client.get(self.needs_url())

                self.assertNotIn(item, list(response.context["items"]))
                self.assertNotContains(response, item.sku)

    def test_draft_delivered_and_cancelled_orders_do_not_exclude(self):
        for status in (
            OrderStatus.DRAFT,
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ):
            with self.subTest(status=status):
                item = self.make_item(
                    name=f"Still needed {status}",
                    sku=f"NEED-{status}",
                    quantity=1,
                    reorder_level=10,
                )
                self.make_order(item, status=status)

                response = self.client.get(self.needs_url())

                self.assertIn(item, list(response.context["items"]))

    def test_create_order_link_carries_item_prefill_param(self):
        item = self.make_item()

        response = self.client.get(self.needs_url())

        order_url = reverse("supplychain:order_create")
        self.assertContains(response, f"{order_url}?items={item.pk}")

    def test_multi_select_form_joins_ids_into_one_order(self):
        first = self.make_item(name="First", sku="FIRST")
        second = self.make_item(name="Second", sku="SECOND")

        response = self.client.get(self.needs_url())
        html = response.content.decode()

        self.assertIn('data-bulk-order', html)
        self.assertIn(f'name="items" value="{first.pk}"', html)
        self.assertIn(f'name="items" value="{second.pk}"', html)
        self.assertIn("data-bulk-items", html)
        # The submit handler rewrites the checked ids into one comma-joined value.
        self.assertIn("join(',')", html)
        self.assertIn(reverse("supplychain:order_create"), html)

    def test_order_prefill_resolves_joined_ids_from_the_list(self):
        first = self.make_item(name="First", sku="FIRST", quantity=2, reorder_level=10)
        second = self.make_item(name="Second", sku="SECOND", quantity=9, reorder_level=10)

        response = self.client.get(
            reverse("supplychain:order_create"),
            {"items": f"{first.pk},{second.pk}"},
        )

        self.assertEqual(response.status_code, 200)
        initial = response.context["formset"].initial_extra
        self.assertEqual(len(initial), 2)
        self.assertEqual(initial[0]["stock_item"], first.pk)
        self.assertEqual(initial[0]["quantity"], 8)
        self.assertEqual(initial[1]["stock_item"], second.pk)
        self.assertEqual(initial[1]["quantity"], 1)
        self.assertContains(response, "2 lines prefilled")

    def test_at_reorder_level_suggests_one_unit(self):
        self.make_item(quantity=10, reorder_level=10)

        response = self.client.get(self.needs_url())

        row = response.context["items"][0]
        self.assertEqual(row.shortfall, 0)
        self.assertEqual(row.suggested_qty, 1)

    def test_empty_state_when_nothing_needs_importing(self):
        self.make_item(quantity=50, reorder_level=10)

        response = self.client.get(self.needs_url())

        self.assertContains(response, "Nothing needs importing")
        self.assertContains(response, "empty-state")

    def test_query_budget_with_50_items(self):
        StockItem.objects.bulk_create(
            [
                StockItem(
                    name=f"Short item {n:02d}",
                    sku=f"SHORT-{n:03d}",
                    quantity=1,
                    reorder_level=10,
                    location="Dhaka Warehouse",
                    supplier=self.local_supplier,
                )
                for n in range(50)
            ]
        )

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.needs_url())

        self.assertLessEqual(
            len(queries), 15, msg=f"needs-import used {len(queries)} queries"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_count"], 50)

    def test_manager_and_hr_can_open_support_and_marketing_cannot(self):
        for role in ("MANAGER", "HR_FINANCE"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(self.needs_url()).status_code, 200)

        for role in ("SUPPORT", "MARKETING"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(self.needs_url()).status_code, 403)


class MovementHistoryTests(ReportsTestCase):
    def test_page_lists_movements_and_links_from_stock_detail(self):
        item = self.make_item()
        self.make_movement(item, 12, reason="Import receipt", user=self.manager)

        response = self.client.get(self.movements_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/movement_history.html")
        self.assertContains(response, item.name)
        self.assertContains(response, "Import receipt")
        self.assertContains(response, self.manager.name)

        detail = self.client.get(reverse("inventory:stock_detail", args=[item.pk]))
        self.assertContains(detail, self.movements_url())

    def test_search_matches_sku_and_name(self):
        denim = self.make_item(name="Blue Denim", sku="DEN-001")
        shirt = self.make_item(name="Red Shirt", sku="SH-001")
        self.make_movement(denim, 5, reason="Receipt")
        self.make_movement(shirt, -2, reason="Issue")

        by_name = self.client.get(self.movements_url(), {"q": "denim"})
        self.assertContains(by_name, "Blue Denim")
        self.assertNotContains(by_name, "Red Shirt")

        by_sku = self.client.get(self.movements_url(), {"q": "SH-001"})
        self.assertContains(by_sku, "Red Shirt")
        self.assertNotContains(by_sku, "Blue Denim")

    def test_user_reason_and_direction_filters(self):
        inbound = self.make_item(name="Inbound Item", sku="IN-1")
        outbound = self.make_item(name="Outbound Item", sku="OUT-1")
        self.make_movement(
            inbound, 15, reason="Import receipt", user=self.manager
        )
        self.make_movement(
            outbound, -4, reason="Showroom issue", user=self.support
        )

        by_user = self.client.get(self.movements_url(), {"user": self.manager.pk})
        self.assertContains(by_user, "Inbound Item")
        self.assertNotContains(by_user, "Outbound Item")

        by_reason = self.client.get(self.movements_url(), {"reason": "showroom"})
        self.assertContains(by_reason, "Outbound Item")
        self.assertNotContains(by_reason, "Inbound Item")

        stock_in = self.client.get(self.movements_url(), {"change": "in"})
        self.assertContains(stock_in, "Inbound Item")
        self.assertNotContains(stock_in, "Outbound Item")

        stock_out = self.client.get(self.movements_url(), {"change": "out"})
        self.assertContains(stock_out, "Outbound Item")
        self.assertNotContains(stock_out, "Inbound Item")

    def test_date_range_filter(self):
        recent = self.make_item(name="Recent Item", sku="REC-1")
        old = self.make_item(name="Old Item", sku="OLD-1")
        self.make_movement(recent, 7, reason="Receipt")
        self.make_movement(old, 9, reason="Receipt", days_ago=20)

        today = timezone.localdate()
        response = self.client.get(
            self.movements_url(),
            {
                "date_from": (today - timedelta(days=6)).isoformat(),
                "date_to": today.isoformat(),
            },
        )

        self.assertContains(response, "Recent Item")
        self.assertNotContains(response, "Old Item")

    def test_empty_state(self):
        response = self.client.get(self.movements_url())

        self.assertContains(response, "No stock movements yet")
        self.assertContains(response, "empty-state")

    def test_manager_and_hr_can_open_support_and_marketing_cannot(self):
        for role in ("MANAGER", "HR_FINANCE"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(self.movements_url()).status_code, 200)

        for role in ("SUPPORT", "MARKETING"):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.client.get(self.movements_url()).status_code, 403)


class ReportAndExportTests(ReportsTestCase):
    def test_report_has_one_section_per_location(self):
        self.make_item(name="Dhaka Item", sku="DHK-1", location="Dhaka Warehouse")
        self.make_item(name="Ctg Item", sku="CTG-1", location="Chattogram Hub")
        self.make_item(name="Sylhet Item", sku="SYL-1", location="Sylhet Depot")

        response = self.client.get(reverse("inventory:stock_report"))

        self.assertEqual(len(response.context["location_groups"]), 3)
        self.assertEqual(
            response.content.decode().count('class="inv-report__location"'), 3
        )

        css = (
            Path(settings.BASE_DIR) / "static/css/apps/inventory.css"
        ).read_text(encoding="utf-8")
        self.assertIn("page-break-before: always", css)
        self.assertIn("break-before: page", css)

    def test_export_csv_matches_on_screen_rows(self):
        self.make_item(name="Alpha Denim", sku="A-1", quantity=4, reorder_level=10)
        self.make_item(name="Beta Shirt", sku="B-1", quantity=30, reorder_level=10)
        self.make_item(name="Gamma Cap", sku="G-1", quantity=0, reorder_level=5)

        page = self.client.get(
            reverse("inventory:stock_list"), {"q": "a"}
        )
        on_screen = [item.sku for item in page.context["items"]]

        export = self.client.get(
            reverse("inventory:stock_export"), {"q": "a"}
        )
        body = b"".join(export.streaming_content).decode("utf-8")
        rows = list(csv.reader(io.StringIO(body)))

        self.assertEqual(rows[0][0], "name")
        self.assertEqual(rows[0][1], "sku")
        self.assertEqual([row[1] for row in rows[1:]], on_screen)
        self.assertEqual(
            [row[0] for row in rows[1:]],
            [item.name for item in page.context["items"]],
        )

    def test_export_ignores_pagination_and_keeps_every_filtered_row(self):
        for n in range(30):
            self.make_item(
                name=f"Bulk {n:02d}", sku=f"BULK-{n:03d}", quantity=20
            )

        page = self.client.get(reverse("inventory:stock_list"), {"page": 2})
        export = self.client.get(reverse("inventory:stock_export"))
        body = b"".join(export.streaming_content).decode("utf-8")
        rows = list(csv.reader(io.StringIO(body)))

        self.assertEqual(len(page.context["items"]), 5)
        self.assertEqual(len(rows) - 1, 30)