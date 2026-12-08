"""JSON serialization helpers (``serialize_x(obj) -> dict``).

Kept deliberately small: the inventory pages render server-side HTML. The
helper exists for the dashboard/list JSON consumers described in 01 §2.2.
"""

from inventory.models import StockStatus


def serialize_stock_item(item):
    """Return the compact stock-item representation used by list JSON."""
    return {
        "id": item.pk,
        "name": item.name,
        "sku": item.sku,
        "quantity": item.quantity,
        "reorder_level": item.reorder_level,
        "location": item.location,
        "status": item.status,
        "status_label": item.get_status_display(),
        "is_low_stock": item.status == StockStatus.LOW_STOCK,
        "supplier": item.supplier.name if item.supplier_id else None,
        "supplier_kind": item.supplier.kind if item.supplier_id else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }