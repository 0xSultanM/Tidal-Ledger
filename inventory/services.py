"""Inventory business logic (WP-1.7).

Views stay thin: every quantity change goes through :func:`update_stock`,
which row-locks the stock item, rejects a negative result, appends a
``StockMovement`` and recomputes ``status`` in one transaction.

:func:`apply_import_receipt` is the inbound half of
``supplychain.services.receive_order`` — it is deliberately kept here because
it owns the stock (and movement) side of a receipt, while supplychain owns the
order/ledger side.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from inventory.models import StockItem, StockMovement, StockStatus


def _lock_item(stock_item_id):
    """Fetch a stock item with a row lock (no-op on SQLite, real on Postgres)."""
    return StockItem.objects.select_for_update().get(pk=stock_item_id)


def update_stock(stock_item_id, delta, reason="", user=None):
    """Apply a signed ``delta`` to a stock item and log a movement.

    Runs in one transaction with ``SELECT … FOR UPDATE`` on the stock row so two
    concurrent adjustments cannot both read the same starting quantity. A
    result below zero is rejected before anything is written.

    Raises ``ValidationError`` on a negative result. Returns the
    :class:`~inventory.models.StockMovement` created.
    """
    with transaction.atomic():
        item = _lock_item(stock_item_id)
        new_quantity = item.quantity + delta
        if new_quantity < 0:
            raise ValidationError(
                f"Cannot reduce {item.sku} by {abs(delta)}: only "
                f"{item.quantity} in stock."
            )

        item.quantity = new_quantity
        item.set_status()
        item.save(update_fields=["quantity", "status", "updated_at"])

        return StockMovement.objects.create(
            stock=item,
            change=delta,
            reason=reason,
            user=user,
        )


def check_availability(stock_item_id, qty):
    """True when at least ``qty`` units of the item can be sold right now."""
    item = StockItem.objects.get(pk=stock_item_id)
    return item.check_availability() and item.quantity >= qty


def reorder_candidates():
    """Items at or below their reorder level, most urgent (biggest shortfall) first.

    Discontinued items are excluded — they are never reordered. The queryset is
    annotated with ``shortfall`` (``reorder_level - quantity``) so callers can
    show the gap without recomputing it.
    """
    return (
        StockItem.objects.filter(quantity__lte=F("reorder_level"))
        .exclude(status=StockStatus.DISCONTINUED)
        .annotate(shortfall=F("reorder_level") - F("quantity"))
        .order_by("-shortfall", "name", "sku")
    )


def apply_import_receipt(order, user=None):
    """Increment stock for every line on ``order`` and log a movement per line.

    Existing lines use their linked ``StockItem``. Lines for a brand-new product
    (``stock_item`` is null) first create a ``StockItem`` from the line
    description with an automatically generated, unique SKU, then link the line
    to it. Returns the list of created movements.

    Callers must already hold the order row lock and guard the order status —
    this helper does *not* check whether the order was delivered before
    (that is :func:`supplychain.services.receive_order`'s job).
    """
    movements = []
    for line in order.items.select_related("stock_item"):
        if line.stock_item_id is None:
            stock_item = StockItem.objects.create(
                name=line.description,
                sku=_sku_for_line(order, line),
                quantity=0,
                supplier_id=order.supplier_id,
                location=order.region,
            )
            line.stock_item = stock_item
            line.save(update_fields=["stock_item", "updated_at"])

        movements.append(
            update_stock(
                line.stock_item_id,
                line.quantity,
                reason=f"Received {order.reference}",
                user=user,
            )
        )
    return movements


def _sku_for_line(order, line):
    """Deterministic, unique SKU for a newly received product line."""
    base = f"{order.reference}-{line.pk}"
    sku = base
    suffix = 1
    while StockItem.objects.filter(sku=sku).exists():
        suffix += 1
        sku = f"{base}-{suffix}"
    return sku[:50]