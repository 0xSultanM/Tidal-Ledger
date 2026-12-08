"""Simulated social intake webhooks + the demo form (01 §2.7; WP-3.3).

``POST /support/webhook/whatsapp/`` and ``/messenger/`` are the provider-facing
side: ``X-Ingest-Token`` is checked against ``settings.INTAKE_TOKEN`` and a JSON
body ``{customer_phone, customer_name, message, external_id?}`` becomes a
ticket. They are ``@csrf_exempt`` because a real provider cannot fetch a Django
CSRF cookie; the shared secret is the authentication boundary instead.

``/support/simulate/`` is the staff-facing demo: a form whose POST calls the
same payload handler server-side, then redirects back with a link to the new
ticket.
"""

from __future__ import annotations

import hmac
import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt

from .models import Ticket
from .services_intake import create_external_ticket

SOURCES = (
    (Ticket.TicketSource.WHATSAPP, "WhatsApp"),
    (Ticket.TicketSource.MESSENGER, "Messenger"),
)


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _token_is_valid(request) -> bool:
    expected = str(getattr(settings, "INTAKE_TOKEN", "") or "")
    supplied = request.headers.get("X-Ingest-Token", "")
    if not expected:
        return False
    # ``hmac.compare_digest`` raises ``TypeError`` for non-ASCII ``str`` values,
    # so compare UTF-8 bytes: a garbled header must be a clean 401, never a 500.
    return hmac.compare_digest(
        supplied.encode("utf-8", "replace"), expected.encode("utf-8")
    )


def _ingest_payload(source: str, payload: dict) -> Ticket:
    """Validate a provider-shaped dict and create the ticket.

    Shared by the webhook views and the staff demo form so both paths exercise
    exactly the same intake rules. Raises ``ValueError`` for a bad body.
    """
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")

    phone = str(payload.get("customer_phone") or "").strip()
    name = str(payload.get("customer_name") or "").strip()
    message = str(payload.get("message") or "").strip()
    if not phone or not message:
        raise ValueError("customer_phone and message are required")

    external_id = payload.get("external_id")
    if external_id in (None, ""):
        external_id = None
    else:
        external_id = str(external_id).strip()

    return create_external_ticket(
        source=source,
        phone=phone,
        name=name,
        message=message,
        external_id=external_id,
    )


def _webhook(request, source: str) -> JsonResponse:
    if request.method != "POST":
        return _error("method not allowed; POST only", 405)
    if not _token_is_valid(request):
        return _error("invalid or missing X-Ingest-Token", 401)
    try:
        payload = json.loads(request.body or b"")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("malformed JSON body", 400)
    try:
        ticket = _ingest_payload(source, payload)
    except ValueError as exc:
        return _error(str(exc), 400)
    return JsonResponse({"ticket_id": ticket.pk}, status=201)


@csrf_exempt
def whatsapp_webhook(request):
    return _webhook(request, Ticket.TicketSource.WHATSAPP)


@csrf_exempt
def messenger_webhook(request):
    return _webhook(request, Ticket.TicketSource.MESSENGER)


@login_required
def ticket_simulate(request):
    """Staff demo form: pretend a WhatsApp/Messenger message just arrived."""
    created = None
    error = ""

    if request.method == "POST":
        source = request.POST.get("source", Ticket.TicketSource.WHATSAPP)
        if source not in Ticket.TicketSource.values:
            source = Ticket.TicketSource.WHATSAPP
        payload = {
            "customer_phone": request.POST.get("phone", ""),
            "customer_name": request.POST.get("name", ""),
            "message": request.POST.get("message", ""),
        }
        try:
            ticket = _ingest_payload(source, payload)
        except ValueError as exc:
            error = str(exc)
        else:
            messages.success(
                request,
                f"Message arrived — ticket #{ticket.pk} is in the support queue.",
            )
            url = reverse("support:ticket_simulate")
            return redirect(f"{url}?created={ticket.pk}")

    created_pk = request.GET.get("created")
    if created_pk:
        created = Ticket.objects.filter(pk=created_pk).first()

    return render(
        request,
        "support/simulate.html",
        {
            "sources": SOURCES,
            "created": created,
            "error": error,
            "form": {
                "phone": request.POST.get("phone", ""),
                "name": request.POST.get("name", ""),
                "message": request.POST.get("message", ""),
                "source": request.POST.get(
                    "source", Ticket.TicketSource.WHATSAPP
                ),
            },
        },
    )