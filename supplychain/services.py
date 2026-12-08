"""Supply-chain business logic (WP-1.7).

``receive_order`` is the money-trail hinge: one transaction row-locks the
order, guards its status (so a double-submit cannot double-apply), increments
stock through the inventory service, flips the order to ``DELIVERED`` and posts
exactly one ``PURCHASE_PAYMENT`` ledger entry.

Tracking helpers are thin wrappers over the model-level querysets so views and
dashboards depend on ``services.py`` (03 §2.2) rather than duplicating filters.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from finance.models import FinanceType, LedgerEntry
from inventory.services import apply_import_receipt
from supplychain.models import (
    OrderKind,
    OrderStatus,
    Supplier,
    SupplyOrder,
    SupplyOrderItem,
)


def receive_order(order_id, user=None):
    """Mark an order delivered, receive its stock and post one ledger entry.

    Allowed starting statuses are ``IN_TRANSIT`` / ``AT_CUSTOMS``; local-vendor
    orders may also be received straight from ``PLACED``. The order row is
    locked for the duration, so two concurrent calls cannot both pass the guard.

    Calling again on a delivered order raises ``ValidationError`` *before* any
    stock, movement or ledger write — the first call's results stand.
    """
    with transaction.atomic():
        order = (
            SupplyOrder.objects.select_for_update()
            .select_related("supplier")
            .get(pk=order_id)
        )

        if order.status == OrderStatus.DELIVERED:
            raise ValidationError("Order already delivered")

        allowed = {OrderStatus.IN_TRANSIT, OrderStatus.AT_CUSTOMS}
        if order.kind == OrderKind.LOCAL_VENDOR:
            allowed.add(OrderStatus.PLACED)
        if order.status not in allowed:
            raise ValidationError(
                f"Cannot receive order in status {order.get_status_display()}."
            )

        # Stock first; a failure anywhere below rolls the whole receipt back.
        apply_import_receipt(order, user=user)

        order.status = OrderStatus.DELIVERED
        order.save(update_fields=["status", "updated_at"])

        LedgerEntry.objects.create(
            type=FinanceType.PURCHASE_PAYMENT,
            amount=order.item_total,
            date=timezone.localdate(),
            description=f"Purchase {order.reference} from {order.supplier.name}",
            counterparty=order.supplier.name,
            user=user,
        )

    return order


# ---------------------------------------------------------------------------
# Tracking reads (01 §4.3)
# ---------------------------------------------------------------------------


def track_incoming(region=None):
    """Orders in transit or at customs; optionally narrowed to one region."""
    queryset = SupplyOrder.track_incoming()
    if region:
        queryset = queryset.filter(region__iexact=region)
    return queryset


def track_pending():
    """Orders placed but not yet shipped."""
    return SupplyOrder.track_pending()


def track_area_order(region):
    """Orders delivering to ``region`` (case-insensitive)."""
    return SupplyOrder.track_area_order(region)


def monitor_stock():
    """Active orders whose lines touch a low/out-of-stock item."""
    return SupplyOrder.monitor_stock()


# ---------------------------------------------------------------------------
# Creation
# ---------------------------------------------------------------------------


def create_order(supplier_id, items, kind, region="", expected_date=None):
    """Create a ``PLACED`` order plus its lines and roll the amount up.

    ``items`` is a list of dicts with ``description``, ``quantity``,
    ``unit_price`` and an optional ``stock_item`` (id or instance; omit for a
    brand-new product). The reference comes from
    :meth:`SupplyOrder.next_reference` and ``amount`` is the sum of line totals.
    """
    if not items:
        raise ValidationError("A supply order needs at least one item.")

    supplier = Supplier.objects.get(pk=supplier_id)
    year = timezone.localdate().year

    with transaction.atomic():
        order = SupplyOrder.objects.create(
            reference=SupplyOrder.next_reference(kind, year),
            supplier=supplier,
            kind=kind,
            region=region or "",
            expected_date=expected_date,
            amount=Decimal("0.00"),
            status=OrderStatus.PLACED,
        )

        amount = Decimal("0.00")
        for row in items:
            quantity = int(row.get("quantity", 0))
            if quantity <= 0:
                raise ValidationError("Order item quantity must be positive.")
            description = (row.get("description") or "").strip()
            if not description:
                raise ValidationError("Order item needs a description.")
            unit_price = Decimal(str(row.get("unit_price", "0.00")))

            SupplyOrderItem.objects.create(
                order=order,
                stock_item=row.get("stock_item"),
                description=description,
                quantity=quantity,
                unit_price=unit_price,
            )
            amount += Decimal(quantity) * unit_price

        order.amount = amount.quantize(Decimal("0.01"))
        order.save(update_fields=["amount", "updated_at"])

    return order