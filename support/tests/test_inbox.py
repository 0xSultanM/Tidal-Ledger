"""Unified inbox, SLA stats and poll endpoint tests — WP-3.5.

Covers the S1 screen (source/status/age chips, search, NEW-first default),
the service-level cards (resolved today, average first response, oldest
unanswered deep link), the 3 s cached ``support_poll`` JSON contract and the
``?fragment=1`` list partial, plus the role boundary and query budget.
"""

from __future__ import annotations

import time
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from core.tests.base import RoleTestCase
from support.models import Customer, Ticket, TicketMessage
from support.views_inbox import POLL_CACHE_KEY

INBOX_URL = reverse("support:ticket_list")
POLL_URL = reverse("support:support_poll")


class InboxTestCase(RoleTestCase):
    """Six deterministic tickets spread across sources, statuses and SLA ages."""

    @classmethod
    def setUpTestData(cls):
        cls.customer_a = Customer.objects.create(
            name="Rahman Traders",
            company="Rahman Traders",
            email="rafiq@rahmantraders.test",
            phone="+8801812345601",
            area="Dhaka",
            since="2019-03-12",
        )
        cls.customer_b = Customer.objects.create(
            name="Alam Electronics",
            company="Alam Electronics & Lighting",
            email="shahid@alamelectronics.test",
            phone="+8801812345603",
            area="Chattogram",
            since="2020-06-01",
        )

    def setUp(self):
        super().setUp()
        cache.clear()
        self.now = timezone.now()

        # Active queue, oldest first (30h, 5h, 2h, 10m).
        self.t_whatsapp = self.make_ticket(
            "WhatsApp order delay",
            source=Ticket.TicketSource.WHATSAPP,
            status=Ticket.TicketStatus.OPEN,
            created_at=self.now - timedelta(hours=30),
        )
        self.t_email = self.make_ticket(
            "Email refund request",
            source=Ticket.TicketSource.EMAIL,
            status=Ticket.TicketStatus.NEW,
            created_at=self.now - timedelta(hours=5),
        )
        self.t_messenger = self.make_ticket(
            "Messenger size question",
            source=Ticket.TicketSource.MESSENGER,
            status=Ticket.TicketStatus.IN_PROGRESS,
            created_at=self.now - timedelta(hours=2),
        )
        self.t_portal = self.make_ticket(
            "Portal invoice copy",
            source=Ticket.TicketSource.PORTAL,
            status=Ticket.TicketStatus.NEW,
            created_at=self.now - timedelta(minutes=10),
        )

        # Resolved today and yesterday (both excluded from the active queue).
        self.t_resolved = self.make_ticket(
            "Phone call resolved",
            source=Ticket.TicketSource.PHONE,
            status=Ticket.TicketStatus.RESOLVED,
            created_at=self.now - timedelta(days=2),
        )
        self.t_resolved_yesterday = self.make_ticket(
            "Old resolved thread",
            source=Ticket.TicketSource.EMAIL,
            status=Ticket.TicketStatus.RESOLVED,
            created_at=self.now - timedelta(days=3),
        )
        Ticket.objects.filter(pk=self.t_resolved_yesterday.pk).update(
            updated_at=self.now - timedelta(days=1)
        )

        # First-response sample: 1h (email) and 3h (resolved) => 2h average.
        self.add_message(
            self.t_email,
            staff=True,
            when=self.now - timedelta(hours=4),
        )
        self.add_message(
            self.t_resolved,
            staff=True,
            when=self.now - timedelta(days=2) + timedelta(hours=3),
        )
        # Neither an internal note nor a customer message counts as a reply.
        self.add_message(
            self.t_whatsapp,
            staff=True,
            internal=True,
            when=self.now - timedelta(hours=29, minutes=30),
        )
        self.add_message(
            self.t_messenger,
            staff=False,
            when=self.now - timedelta(hours=1, minutes=50),
        )

    # -- helpers ----------------------------------------------------------
    def make_ticket(
        self,
        title,
        *,
        customer=None,
        source=Ticket.TicketSource.WHATSAPP,
        status=Ticket.TicketStatus.NEW,
        assigned_to=None,
        created_at=None,
    ):
        ticket = Ticket.objects.create(
            customer=customer or self.customer_a,
            title=title,
            description="Customer reports an issue.",
            source=source,
            status=status,
            assigned_to=assigned_to,
        )
        if created_at is not None:
            Ticket.objects.filter(pk=ticket.pk).update(created_at=created_at)
            ticket.refresh_from_db()
        return ticket

    def add_message(self, ticket, *, staff, when=None, internal=False):
        message = TicketMessage.objects.create(
            ticket=ticket,
            sender_user=self.support if staff else None,
            body="Internal note." if internal else "Message body.",
            is_internal_note=internal,
        )
        if when is not None:
            TicketMessage.objects.filter(pk=message.pk).update(created_at=when)
        return message

    def open_inbox(self, **params):
        self.login_as(Role.SUPPORT)
        return self.client.get(INBOX_URL, params)

    def titles(self, response):
        return [ticket.title for ticket in response.context["tickets"]]

    # -- S1 screen --------------------------------------------------------
    def test_inbox_renders_source_chips_with_counts(self):
        response = self.open_inbox()
        self.assertEqual(response.status_code, 200)

        chips = {
            chip["value"]: chip["count"] for chip in response.context["source_chips"]
        }
        self.assertEqual(chips[""], 4)  # all sources = active queue
        self.assertEqual(chips["WHATSAPP"], 1)
        self.assertEqual(chips["MESSENGER"], 1)
        self.assertEqual(chips["EMAIL"], 1)
        self.assertEqual(chips["PORTAL"], 1)
        self.assertEqual(chips["PHONE"], 0)  # the phone ticket is resolved

        body = response.content.decode()
        for label in ("WhatsApp", "Messenger", "Email", "Phone", "Portal"):
            self.assertIn(label, body)
        self.assertIn('data-label="Source"', body)
        self.assertIn("inbox-chip__count", body)

        whatsapp_chip = next(
            chip
            for chip in response.context["source_chips"]
            if chip["value"] == "WHATSAPP"
        )
        self.assertIn("source=WHATSAPP", whatsapp_chip["url"])

    def test_source_filter_narrows_the_queue(self):
        response = self.open_inbox(source="WHATSAPP")
        self.assertEqual(response.context["source_filter"], "WHATSAPP")
        self.assertEqual(self.titles(response), [self.t_whatsapp.title])
        self.assertNotIn(self.t_email.title, response.content.decode())

    def test_status_filter_and_all_statuses(self):
        resolved = self.open_inbox(status="RESOLVED")
        self.assertEqual(
            set(self.titles(resolved)),
            {self.t_resolved.title, self.t_resolved_yesterday.title},
        )

        everything = self.open_inbox(status="ALL")
        self.assertEqual(everything.context["total_count"], 6)

    def test_default_queue_pins_new_then_oldest_first(self):
        response = self.open_inbox()
        self.assertEqual(
            self.titles(response),
            [
                self.t_email.title,      # NEW group, oldest NEW first
                self.t_portal.title,     # NEW group, newest NEW
                self.t_whatsapp.title,   # oldest carrying work
                self.t_messenger.title,
            ],
        )
        body = response.content.decode()
        self.assertLess(
            body.index(self.t_email.title), body.index(self.t_portal.title)
        )

    def test_newest_new_is_pinned_above_an_older_open_ticket(self):
        """A fresh intake ticket must not be buried under older OPEN work."""
        response = self.open_inbox()
        titles = self.titles(response)
        self.assertLess(
            titles.index(self.t_portal.title),
            titles.index(self.t_whatsapp.title),
        )

    def test_sla_bucket_counts_match_the_queue(self):
        response = self.open_inbox()
        buckets = {chip["key"]: chip["count"] for chip in response.context["sla_chips"]}
        self.assertEqual(
            buckets,
            {"lt1h": 1, "1to4h": 1, "4to24h": 1, "gt24h": 1},
        )
        self.assertEqual(response.context["sla_total"], 4)

    def test_age_filter_narrows_to_the_bucket(self):
        response = self.open_inbox(age="gt24h")
        self.assertEqual(self.titles(response), [self.t_whatsapp.title])

    def test_assignee_filter_me_and_unassigned(self):
        Ticket.objects.filter(pk=self.t_portal.pk).update(assigned_to=self.support)

        mine = self.open_inbox(assignee="me")
        self.assertEqual(self.titles(mine), [self.t_portal.title])

        unassigned = self.open_inbox(assignee="none")
        self.assertEqual(
            set(self.titles(unassigned)),
            {self.t_whatsapp.title, self.t_email.title, self.t_messenger.title},
        )

    def test_resolved_today_and_average_first_response(self):
        response = self.open_inbox()
        self.assertEqual(response.context["resolved_today"], 1)
        self.assertAlmostEqual(
            response.context["avg_first_response_seconds"], 7200, places=3
        )
        self.assertEqual(response.context["avg_first_response_display"], "2h 00m")

    def test_oldest_unanswered_card_deep_links_to_the_thread(self):
        response = self.open_inbox()
        self.assertEqual(
            response.context["oldest_unanswered"].pk, self.t_whatsapp.pk
        )
        self.assertContains(
            response,
            reverse("support:ticket_detail", args=[self.t_whatsapp.pk]),
        )
        self.assertContains(response, "Oldest unanswered")

    def test_fragment_returns_only_the_list_partial(self):
        response = self.open_inbox(fragment="1")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn("<html", body.lower())
        self.assertNotIn("<nav class=\"breadcrumbs\"", body)
        self.assertIn('data-label="Ticket"', body)
        self.assertIn("inbox-list", body)

    # -- poll endpoint ----------------------------------------------------
    def test_poll_payload_shape_and_counts_match_database(self):
        self.login_as(Role.SUPPORT)
        response = self.client.get(POLL_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

        payload = response.json()
        for key in ("counts", "unresolved", "total", "latest", "value"):
            self.assertIn(key, payload)

        for status in Ticket.TicketStatus.values:
            with self.subTest(status=status):
                self.assertEqual(
                    payload["counts"][status],
                    Ticket.objects.filter(status=status).count(),
                )
        self.assertEqual(payload["total"], Ticket.objects.count())
        self.assertEqual(payload["unresolved"], 4)

        latest_ids = [row["id"] for row in payload["latest"]]
        expected_ids = list(
            Ticket.objects.order_by("-created_at", "-pk").values_list(
                "pk", flat=True
            )[:5]
        )
        self.assertEqual(latest_ids, expected_ids)
        self.assertTrue(all(row["title"] for row in payload["latest"]))

    def test_poll_payload_is_cached_for_three_seconds(self):
        self.login_as(Role.SUPPORT)
        first = self.client.get(POLL_URL).json()

        Ticket.objects.all().delete()
        second = self.client.get(POLL_URL).json()
        self.assertEqual(second["counts"], first["counts"])

        cache.delete(POLL_CACHE_KEY)
        third = self.client.get(POLL_URL).json()
        self.assertEqual(third["total"], 0)

    def test_poll_payload_answers_in_under_100ms(self):
        self.login_as(Role.SUPPORT)
        cache.clear()
        started = time.perf_counter()
        response = self.client.get(POLL_URL)
        elapsed = time.perf_counter() - started
        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, 0.100, f"poll took {elapsed * 1000:.1f} ms")

    def test_poll_cold_cache_with_a_full_inbox_answers_in_under_100ms(self):
        # The NFR budget is measured on the cold path (a cache miss builds the
        # aggregate), so exercise it with a realistic queue size, not just the
        # six fixture rows.
        for number in range(94):
            self.make_ticket(f"Scale ticket {number:03d}")
        self.login_as(Role.SUPPORT)
        cache.clear()

        started = time.perf_counter()
        response = self.client.get(POLL_URL)
        elapsed = time.perf_counter() - started

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], Ticket.objects.count())
        self.assertLess(elapsed, 0.100, f"poll took {elapsed * 1000:.1f} ms")

    def test_poll_cache_is_shorter_than_the_five_second_browser_cycle(self):
        # The inbox poller fires every 5 s (static/js/app.js). If the cache
        # outlived that cycle, a new intake ticket could miss the next poll and
        # break the "appears within one 5 s poll" demo contract.
        from support.views_inbox import POLL_CACHE_SECONDS

        self.assertLess(POLL_CACHE_SECONDS, 5)

    def test_new_intake_ticket_appears_on_the_next_uncached_poll(self):
        from support.services_intake import create_external_ticket

        self.login_as(Role.SUPPORT)
        # Warm the cache with the pre-intake counts, then simulate the browser's
        # next cycle by clearing the expired 3 s entry.
        before = self.client.get(POLL_URL).json()
        ticket = create_external_ticket(
            source=Ticket.TicketSource.WHATSAPP,
            phone="+8801700012345",
            name="Poll Buyer",
            message="Polled WhatsApp message",
            external_id="poll-visible-0001",
        )
        self.assertEqual(self.client.get(POLL_URL).json()["total"], before["total"])

        cache.delete(POLL_CACHE_KEY)
        after = self.client.get(POLL_URL).json()
        self.assertEqual(after["total"], before["total"] + 1)
        self.assertEqual(after["counts"][Ticket.TicketStatus.NEW], before["counts"][Ticket.TicketStatus.NEW] + 1)
        self.assertEqual(after["latest"][0]["id"], ticket.pk)

    def test_poll_requires_login_and_staff_role(self):
        anonymous = self.client.get(POLL_URL)
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn("/login/", anonymous["Location"])

        for role in (Role.MARKETING, Role.CUSTOMER, Role.HR_FINANCE):
            with self.subTest(role=role.value):
                self.login_as(role)
                self.assertEqual(self.client.get(POLL_URL).status_code, 403)

    # -- page-level role boundary + performance ---------------------------
    def test_inbox_is_blocked_for_marketing_and_customer(self):
        for role in (Role.MARKETING, Role.CUSTOMER, Role.HR_FINANCE):
            with self.subTest(role=role.value):
                self.login_as(role)
                self.assertEqual(self.client.get(INBOX_URL).status_code, 403)

    def test_query_budget_with_fifty_extra_tickets(self):
        for number in range(50):
            self.make_ticket(f"Scale ticket {number:02d}")

        self.login_as(Role.SUPPORT)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(INBOX_URL)
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(captured), 15)
        self.assertEqual(len(response.context["page_obj"].object_list), 20)