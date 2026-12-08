"""View tests for the supply-chain monitor + HR data entry (WP-2.9)."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from finance.models import LedgerEntry
from inventory.models import StockItem
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplierKind,
    SupplyOrder,
    SupplyOrderItem,
)


class MonitorBase(RoleTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("MANAGER")
        self.intl = Supplier.objects.create(
            name="Shenzhen Fabrics",
            country="China",
            kind=SupplierKind.INTERNATIONAL,
        )
        self.local = Supplier.objects.create(
            name="Dhaka Textiles",
            kind=SupplierKind.LOCAL_VENDOR,
        )
        self.url = reverse("supplychain:order_monitor")

    def make_order(
        self,
        reference,
        *,
        kind=OrderKind.IMPORT,
        status=OrderStatus.IN_TRANSIT,
        region="",
        expected_date=None,
        amount=Decimal("100.00"),
    ):
        supplier = self.local if kind == OrderKind.LOCAL_VENDOR else self.intl
        return SupplyOrder.objects.create(
            reference=reference,
            supplier=supplier,
            kind=kind,
            region=region,
            status=status,
            expected_date=expected_date,
            amount=amount,
        )

    def add_line(self, order, quantity=5, unit_price="100.00", stock_item=None):
        return SupplyOrderItem.objects.create(
            order=order,
            stock_item=stock_item,
            description=stock_item.name if stock_item else "Ordered product",
            quantity=quantity,
            unit_price=Decimal(unit_price),
        )

    def board_refs(self, response):
        return {order.reference for order in response.context["orders"]}


class MonitorBoardTests(MonitorBase):
    def test_board_shows_in_transit_and_customs_plus_local_placed(self):
        transit = self.make_order("IMP-2026-001", status=OrderStatus.IN_TRANSIT)
        customs = self.make_order("IMP-2026-002", status=OrderStatus.AT_CUSTOMS)
        delivered = self.make_order("IMP-2026-003", status=OrderStatus.DELIVERED)
        import_placed = self.make_order("IMP-2026-004", status=OrderStatus.PLACED)
        local_placed = self.make_order(
            "LOC-2026-001",
            kind=OrderKind.LOCAL_VENDOR,
            status=OrderStatus.PLACED,
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        refs = self.board_refs(response)
        self.assertIn(transit.reference, refs)
        self.assertIn(customs.reference, refs)
        self.assertIn(local_placed.reference, refs)
        self.assertNotIn(delivered.reference, refs)
        self.assertNotIn(import_placed.reference, refs)
        self.assertContains(response, "In Transit")
        self.assertContains(response, "At Customs")

    def test_region_filter_narrows_the_board_and_keeps_tab_links(self):
        dhaka = self.make_order("IMP-2026-010", region="Dhaka")
        self.make_order("IMP-2026-011", region="Chattogram")
        self.make_order("IMP-2026-012", region="Sylhet")

        response = self.client.get(self.url, {"region": "Dhaka"})

        self.assertEqual(response.context["region"], "Dhaka")
        self.assertEqual(self.board_refs(response), {dhaka.reference})
        for tab in response.context["tabs"]:
            self.assertIn("region=Dhaka", tab["url"])
        self.assertContains(response, "All regions")

    def test_track_tabs_use_incoming_pending_and_area_services(self):
        incoming = self.make_order(
            "IMP-2026-020", status=OrderStatus.IN_TRANSIT, region="Dhaka"
        )
        placed_import = self.make_order("IMP-2026-021", status=OrderStatus.PLACED)
        placed_local = self.make_order(
            "LOC-2026-020",
            kind=OrderKind.LOCAL_VENDOR,
            status=OrderStatus.PLACED,
        )
        area_order = self.make_order(
            "IMP-2026-022", status=OrderStatus.IN_TRANSIT, region="Chattogram"
        )

        response = self.client.get(self.url, {"track": "pending"})
        pending_refs = self.board_refs(response)
        self.assertIn(placed_import.reference, pending_refs)
        self.assertIn(placed_local.reference, pending_refs)
        self.assertNotIn(incoming.reference, pending_refs)

        response = self.client.get(
            self.url, {"track": "area", "region": "Chattogram"}
        )
        self.assertEqual(self.board_refs(response), {area_order.reference})

        # Area track also works without a region: every live regional order.
        response = self.client.get(self.url, {"track": "area"})
        area_refs = self.board_refs(response)
        self.assertIn(area_order.reference, area_refs)
        self.assertIn(incoming.reference, area_refs)

    def test_fragment_refresh_reflects_a_status_change_on_same_route(self):
        order = self.make_order("IMP-2026-030", status=OrderStatus.IN_TRANSIT)

        first = self.client.get(self.url, {"fragment": "1"})
        self.assertTemplateUsed(first, "supplychain/monitor_board.html")
        self.assertTemplateNotUsed(first, "base.html")
        self.assertContains(first, "In Transit")

        order.status = OrderStatus.AT_CUSTOMS
        order.save(update_fields=["status", "updated_at"])

        second = self.client.get(self.url, {"fragment": "1"})
        self.assertTemplateUsed(second, "supplychain/monitor_board.html")
        self.assertContains(second, "At Customs")
        self.assertEqual(second.status_code, 200)

    def test_sync_fragment_returns_plain_text_counts(self):
        self.make_order("IMP-2026-040", status=OrderStatus.IN_TRANSIT)
        self.make_order("IMP-2026-041", status=OrderStatus.AT_CUSTOMS)

        response = self.client.get(self.url, {"fragment": "1", "sync": "1"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        body = response.content.decode("utf-8")
        self.assertIn("1 in transit", body)
        self.assertIn("1 at customs", body)
        self.assertIn("updated", body)

    def test_poll_uses_shared_helper_and_never_set_interval(self):
        self.make_order("IMP-2026-050")

        response = self.client.get(self.url)

        self.assertContains(response, "data-poll=")
        self.assertContains(response, "fragment=1&amp;sync=1")
        self.assertContains(response, 'data-poll-target="#monitor-sync-text"')
        self.assertNotContains(response, "setInterval")
        template = (
            Path(settings.BASE_DIR)
            / "templates"
            / "supplychain"
            / "monitor.html"
        )
        self.assertNotIn("setInterval", template.read_text(encoding="utf-8"))

    def test_overdue_order_is_flagged_with_days(self):
        today = timezone.localdate()
        overdue = self.make_order(
            "IMP-2026-060",
            expected_date=today - timedelta(days=3),
        )
        upcoming = self.make_order(
            "IMP-2026-061",
            expected_date=today + timedelta(days=2),
        )

        response = self.client.get(self.url)

        rows = {order.reference: order for order in response.context["orders"]}
        self.assertEqual(rows[overdue.reference].days_overdue, 3)
        self.assertEqual(rows[upcoming.reference].days_remaining, 2)
        self.assertContains(response, "3 days overdue")
        self.assertContains(response, "In 2 days")
        self.assertContains(response, 'class="is-overdue"')

    def test_every_cell_has_a_mobile_data_label(self):
        self.make_order("IMP-2026-070")

        response = self.client.get(self.url)

        for label in (
            "Order",
            "Supplier",
            "Region",
            "ETA",
            "Days overdue",
            "Status",
            "Update",
        ):
            with self.subTest(label=label):
                self.assertContains(response, f'data-label="{label}"')
        self.assertNotContains(response, 'style="')

    def test_query_budget_with_fifty_orders(self):
        for index in range(50):
            status = [
                OrderStatus.IN_TRANSIT,
                OrderStatus.AT_CUSTOMS,
                OrderStatus.PLACED,
            ][index % 3]
            self.make_order(
                f"IMP-2026-{index:03d}",
                status=status,
                region=("Dhaka", "Chattogram", "Sylhet")[index % 3],
            )

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 15)


class MonitorUpdateTests(MonitorBase):
    def test_hr_finance_can_update_status_with_a_note(self):
        order = self.make_order(
            "IMP-2026-100",
            status=OrderStatus.IN_TRANSIT,
            region="Dhaka",
        )
        self.login_as("HR_FINANCE")

        response = self.client.post(
            self.url,
            {
                "order": order.pk,
                "status": OrderStatus.AT_CUSTOMS,
                "note": "Customs cleared",
                "track": "incoming",
                "region": "Dhaka",
            },
        )

        self.assertRedirects(
            response,
            f"{self.url}?region=Dhaka",
            fetch_redirect_response=False,
        )
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.AT_CUSTOMS)
        follow = self.client.get(response["Location"])
        self.assertContains(follow, "Customs cleared")
        self.assertContains(follow, "At Customs")

    def test_manager_can_update_status(self):
        order = self.make_order("IMP-2026-101", status=OrderStatus.IN_TRANSIT)

        response = self.client.post(
            self.url,
            {"order": order.pk, "status": OrderStatus.AT_CUSTOMS},
        )

        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.AT_CUSTOMS)

    def test_marketing_cannot_view_or_update(self):
        order = self.make_order("IMP-2026-102", status=OrderStatus.IN_TRANSIT)
        self.login_as("MARKETING")

        self.assertEqual(self.client.get(self.url).status_code, 403)
        response = self.client.post(
            self.url,
            {"order": order.pk, "status": OrderStatus.AT_CUSTOMS},
        )
        self.assertEqual(response.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.IN_TRANSIT)

    def test_illegal_transition_is_rejected(self):
        stock = StockItem.objects.create(
            name="Blue Denim", sku="DEN-100", quantity=0, supplier=self.intl
        )
        order = self.make_order("IMP-2026-103", status=OrderStatus.PLACED)
        self.add_line(order, stock_item=stock)

        response = self.client.post(
            self.url,
            {"order": order.pk, "status": OrderStatus.DELIVERED},
            follow=True,
        )

        order.refresh_from_db()
        stock.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertEqual(stock.quantity, 0)
        self.assertEqual(LedgerEntry.objects.count(), 0)
        self.assertContains(response, "not a legal next step")

    def test_delivered_through_monitor_receives_stock_and_ledger_once(self):
        stock = StockItem.objects.create(
            name="Blue Denim", sku="DEN-101", quantity=0, supplier=self.intl
        )
        order = self.make_order("IMP-2026-104", status=OrderStatus.IN_TRANSIT)
        self.add_line(order, stock_item=stock)

        response = self.client.post(
            self.url,
            {"order": order.pk, "status": OrderStatus.DELIVERED},
            follow=True,
        )

        order.refresh_from_db()
        stock.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(stock.quantity, 5)
        self.assertEqual(LedgerEntry.objects.count(), 1)
        self.assertContains(response, "stock and ledger updated")

        # A replayed POST is no longer a legal transition (DELIVERED is terminal).
        self.client.post(
            self.url,
            {"order": order.pk, "status": OrderStatus.DELIVERED},
        )
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, 5)
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_update_select_lists_only_legal_next_statuses(self):
        order = self.make_order("IMP-2026-105", status=OrderStatus.IN_TRANSIT)

        response = self.client.get(self.url)

        self.assertContains(response, 'value="AT_CUSTOMS"')
        self.assertContains(response, 'value="DELIVERED"')
        self.assertContains(response, 'value="CANCELLED"')
        self.assertNotContains(response, 'value="PLACED"')
        self.assertNotContains(response, 'value="DRAFT"')
        self.assertContains(response, 'name="note"')
        self.assertContains(
            response, reverse("supplychain:order_detail", kwargs={"pk": order.pk})
        )