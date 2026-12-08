"""Simulated intake webhook + demo form tests — WP-3.3 (01 §2.7)."""

from __future__ import annotations

import json
import uuid
from datetime import date

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.base import RoleTestCase
from support.models import Customer, Ticket

WHATSAPP_URL = reverse("support:whatsapp_webhook")
MESSENGER_URL = reverse("support:messenger_webhook")
SIMULATE_URL = reverse("support:ticket_simulate")


class IngestTestCase(TestCase):
    """Shared helpers for the webhook contract."""

    def setUp(self):
        self.token = settings.INTAKE_TOKEN

    def post_json(self, url, payload, token=None, client=None):
        headers = {}
        if token is not None:
            headers["X-Ingest-Token"] = token
        return (client or self.client).post(
            url,
            data=json.dumps(payload),
            content_type="application/json",
            headers=headers,
        )

    def payload(self, **overrides):
        data = {
            "customer_phone": "+880 1711 000001",
            "customer_name": "Rahman Traders",
            "message": "Assalamu alaikum, when will my order arrive?",
        }
        data.update(overrides)
        return data


class WebhookAuthTests(IngestTestCase):
    def test_valid_token_and_body_creates_whatsapp_ticket(self):
        response = self.post_json(WHATSAPP_URL, self.payload(), self.token)
        self.assertEqual(response.status_code, 201)
        ticket_id = response.json()["ticket_id"]

        ticket = Ticket.objects.get(pk=ticket_id)
        self.assertEqual(ticket.source, Ticket.TicketSource.WHATSAPP)
        self.assertIsNone(ticket.created_by)
        self.assertEqual(ticket.status, Ticket.TicketStatus.NEW)
        self.assertEqual(ticket.priority, Ticket.Priority.MEDIUM)
        self.assertEqual(ticket.description, "Assalamu alaikum, when will my order arrive?")

        # Appears in the queue queryset the inbox will use.
        self.assertIn(ticket, Ticket.objects.all())

    def test_messenger_endpoint_sets_messenger_source(self):
        response = self.post_json(
            MESSENGER_URL,
            self.payload(customer_phone="+880 1711 000002"),
            self.token,
        )
        self.assertEqual(response.status_code, 201)
        ticket = Ticket.objects.get(pk=response.json()["ticket_id"])
        self.assertEqual(ticket.source, Ticket.TicketSource.MESSENGER)
        self.assertIsNone(ticket.created_by)

    def test_missing_token_is_rejected(self):
        response = self.post_json(WHATSAPP_URL, self.payload())
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.json())
        self.assertFalse(Ticket.objects.exists())

    def test_bad_token_is_rejected(self):
        response = self.post_json(WHATSAPP_URL, self.payload(), "not-the-token")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(Ticket.objects.exists())

    def test_get_is_method_not_allowed(self):
        response = self.client.get(WHATSAPP_URL, headers={"X-Ingest-Token": self.token})
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Content-Type"], "application/json")

    def test_malformed_json_is_bad_request(self):
        response = self.client.post(
            WHATSAPP_URL,
            data="{this is not json",
            content_type="application/json",
            headers={"X-Ingest-Token": self.token},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("malformed", response.json()["error"])

    def test_missing_required_fields_is_bad_request(self):
        response = self.post_json(WHATSAPP_URL, {"message": "hi"}, self.token)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Ticket.objects.exists())

    def test_phone_without_digits_is_bad_request_not_a_500(self):
        response = self.post_json(
            WHATSAPP_URL,
            self.payload(customer_phone="not-a-number"),
            self.token,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("customer_phone", response.json()["error"])
        self.assertFalse(Ticket.objects.exists())
        self.assertFalse(Customer.objects.exists())

    def test_two_numeric_less_phones_never_collide_on_the_unique_email(self):
        # Regression: both payloads used to synthesise ``@intake.local`` and the
        # second ``Customer.email`` insert raised IntegrityError (a 500).
        first = self.post_json(
            WHATSAPP_URL, self.payload(customer_phone="n/a"), self.token
        )
        second = self.post_json(
            WHATSAPP_URL,
            self.payload(customer_phone="(unknown)"),
            self.token,
        )
        self.assertEqual(first.status_code, 400)
        self.assertEqual(second.status_code, 400)
        self.assertFalse(Customer.objects.exists())

    def test_non_object_json_body_is_bad_request(self):
        response = self.post_json(WHATSAPP_URL, ["not", "an", "object"], self.token)
        self.assertEqual(response.status_code, 400)
        self.assertIn("object", response.json()["error"])
        self.assertFalse(Ticket.objects.exists())

    def test_empty_body_is_bad_request(self):
        response = self.client.post(
            WHATSAPP_URL,
            data="",
            content_type="application/json",
            headers={"X-Ingest-Token": self.token},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("malformed", response.json()["error"])

    def test_non_ascii_token_is_rejected_not_a_server_error(self):
        # Regression: ``hmac.compare_digest`` raises TypeError on non-ASCII str,
        # so a garbled X-Ingest-Token used to surface as a 500.
        response = self.post_json(
            WHATSAPP_URL, self.payload(), "dév-intake-token"
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.json())

    def test_messenger_endpoint_has_the_same_405_and_400_contract(self):
        get_response = self.client.get(
            MESSENGER_URL, headers={"X-Ingest-Token": self.token}
        )
        self.assertEqual(get_response.status_code, 405)

        malformed = self.client.post(
            MESSENGER_URL,
            data="{oops",
            content_type="application/json",
            headers={"X-Ingest-Token": self.token},
        )
        self.assertEqual(malformed.status_code, 400)

        missing_fields = self.post_json(MESSENGER_URL, {}, self.token)
        self.assertEqual(missing_fields.status_code, 400)
        self.assertFalse(Ticket.objects.exists())

    def test_put_is_method_not_allowed(self):
        response = self.client.put(
            WHATSAPP_URL,
            data=json.dumps(self.payload()),
            content_type="application/json",
            headers={"X-Ingest-Token": self.token},
        )
        self.assertEqual(response.status_code, 405)

    def test_csrf_exempt_without_csrf_cookie_but_token_verified(self):
        # enforce_csrf_checks=True proves the only gate is X-Ingest-Token.
        csrf_client = Client(enforce_csrf_checks=True)
        response = self.post_json(
            WHATSAPP_URL, self.payload(), self.token, client=csrf_client
        )
        self.assertEqual(response.status_code, 201)

        # …and the token is still mandatory even for a CSRF-exempt POST.
        rejected = self.post_json(
            WHATSAPP_URL,
            self.payload(customer_phone="+880 1711 000099"),
            "wrong",
            client=csrf_client,
        )
        self.assertEqual(rejected.status_code, 401)


class IdempotencyTests(IngestTestCase):
    def test_same_external_id_twice_returns_one_ticket(self):
        external_id = f"wa-{uuid.uuid4().hex}"
        payload = self.payload(external_id=external_id)

        first = self.post_json(WHATSAPP_URL, payload, self.token)
        second = self.post_json(WHATSAPP_URL, payload, self.token)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json()["ticket_id"], second.json()["ticket_id"])
        self.assertEqual(Ticket.objects.count(), 1)

    def test_missing_external_id_creates_a_ticket_each_time(self):
        first = self.post_json(WHATSAPP_URL, self.payload(), self.token)
        second = self.post_json(WHATSAPP_URL, self.payload(), self.token)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(first.json()["ticket_id"], second.json()["ticket_id"])
        self.assertEqual(Ticket.objects.count(), 2)

    def test_replay_with_changed_message_returns_the_original_ticket(self):
        external_id = f"wa-{uuid.uuid4().hex}"
        first = self.post_json(
            WHATSAPP_URL,
            self.payload(external_id=external_id, message="first message"),
            self.token,
        )
        second = self.post_json(
            WHATSAPP_URL,
            self.payload(
                external_id=external_id,
                customer_phone="+880 1799 000000",
                message="provider retry with a different payload",
            ),
            self.token,
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json()["ticket_id"], second.json()["ticket_id"])
        ticket = Ticket.objects.get(pk=first.json()["ticket_id"])
        self.assertEqual(ticket.description, "first message")
        self.assertEqual(Ticket.objects.count(), 1)


class CustomerResolutionTests(IngestTestCase):
    def test_unknown_phone_auto_creates_customer_with_documented_fields(self):
        response = self.post_json(
            WHATSAPP_URL,
            self.payload(
                customer_phone="+880 1711 000123",
                customer_name="Brand New Buyer",
            ),
            self.token,
        )
        self.assertEqual(response.status_code, 201)

        customer = Ticket.objects.get(pk=response.json()["ticket_id"]).customer
        self.assertEqual(customer.name, "Brand New Buyer")
        self.assertEqual(customer.phone, "8801711000123")
        self.assertEqual(customer.area, "Dhaka")
        self.assertEqual(customer.since, timezone.localdate())
        self.assertEqual(customer.email, "8801711000123@intake.local")

    def test_known_phone_reuses_existing_customer(self):
        existing = Customer.objects.create(
            name="Alam Electronics",
            company="Alam Electronics & Lighting",
            email="alam@example.com",
            phone="+8801812345601",
            area="Chattogram",
            since=date(2020, 6, 1),
        )
        response = self.post_json(
            WHATSAPP_URL,
            self.payload(
                customer_phone="8801812345601",
                customer_name="Ignored Name",
            ),
            self.token,
        )
        self.assertEqual(response.status_code, 201)

        ticket = Ticket.objects.get(pk=response.json()["ticket_id"])
        self.assertEqual(ticket.customer_id, existing.pk)
        self.assertEqual(Customer.objects.count(), 1)
        self.assertEqual(ticket.customer.name, "Alam Electronics")


class SimulatePageTests(RoleTestCase):
    def test_support_gets_the_demo_form(self):
        self.login_as("SUPPORT")
        response = self.client.get(SIMULATE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "support/simulate.html")
        self.assertContains(response, "Send demo WhatsApp message")
        self.assertContains(response, 'name="phone"')
        self.assertContains(response, 'name="message"')

    def test_marketing_is_forbidden(self):
        self.login_as("MARKETING")
        response = self.client.get(SIMULATE_URL)
        self.assertEqual(response.status_code, 403)

    def test_customer_is_forbidden(self):
        self.login_as("CUSTOMER")
        self.assertEqual(self.client.get(SIMULATE_URL).status_code, 403)

    def test_anonymous_is_redirected_to_login(self):
        self.assertEqual(self.client.get(SIMULATE_URL).status_code, 302)

    def test_post_creates_ticket_and_redirects_with_link(self):
        self.login_as("SUPPORT")
        response = self.client.post(
            SIMULATE_URL,
            {
                "phone": "+880 1711 000321",
                "name": "Demo Buyer",
                "message": "Bhai 2 boxes damaged, need replacement",
                "source": Ticket.TicketSource.WHATSAPP,
            },
        )
        self.assertEqual(response.status_code, 302)
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.source, Ticket.TicketSource.WHATSAPP)
        self.assertIsNone(ticket.created_by)
        self.assertIn(f"created={ticket.pk}", response["Location"])

        follow_up = self.client.get(response["Location"])
        self.assertContains(follow_up, "Message arrived")