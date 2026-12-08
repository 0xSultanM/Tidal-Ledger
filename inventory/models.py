"""Inventory schema (01 §4.2).

``StockItem`` is the stock master row; ``StockMovement`` is the append-only
evidence trail behind every ``update_stock()`` call. Status is derived from
quantity against ``reorder_level`` by :meth:`StockItem.set_status`, except for
the two manually-managed states ``INCOMING`` and ``DISCONTINUED`` which are
never overwritten automatically.
"""

from django.conf import settings
from django.db import models, transaction
from django.db.models import Count


class StockStatus(models.TextChoices):
    IN_STOCK = "IN_STOCK", "In stock"
    LOW_STOCK = "LOW_STOCK", "Low stock"
    OUT_OF_STOCK = "OUT_OF_STOCK", "Out of stock"
    INCOMING = "INCOMING", "Incoming"
    DISCONTINUED = "DISCONTINUED", "Discontinued"


class StockItem(models.Model):
    """A product held in a warehouse/area (diagram: ``Stock``)."""

    name = models.CharField(max_length=200)
    sku = models.CharField(
        max_length=50,
        unique=True,
        help_text="Stable business key used by CSV import and invoice lines.",
    )
    quantity = models.PositiveIntegerField(default=0)
    reorder_level = models.PositiveIntegerField(
        default=10,
        help_text="At or below this quantity the item becomes LOW_STOCK.",
    )
    location = models.CharField(max_length=100, blank=True)
    status = models.CharField(
        max_length=20,
        choices=StockStatus.choices,
        default=StockStatus.IN_STOCK,
    )
    supplier = models.ForeignKey(
        "supplychain.Supplier",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_items",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "sku"]
        verbose_name = "stock item"
        verbose_name_plural = "stock items"

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def save(self, *args, **kwargs):
        # Keep status in sync on every write; set_status() itself leaves the
        # manually managed INCOMING / DISCONTINUED states untouched.
        self.set_status()
        super().save(*args, **kwargs)

    def set_status(self):
        """Recompute ``status`` from ``quantity`` vs ``reorder_level``.

        ``INCOMING`` and ``DISCONTINUED`` are manual states and are never
        auto-overwritten. The caller is responsible for saving the instance
        (``StockItem.save()`` calls this before writing).
        """
        if self.status in (StockStatus.INCOMING, StockStatus.DISCONTINUED):
            return self.status
        if self.quantity == 0:
            self.status = StockStatus.OUT_OF_STOCK
        elif self.quantity <= self.reorder_level:
            self.status = StockStatus.LOW_STOCK
        else:
            self.status = StockStatus.IN_STOCK
        return self.status

    def check_availability(self):
        """True when the item can be sold right now."""
        return self.quantity > 0 and self.status != StockStatus.DISCONTINUED

    def update_stock(self, delta, reason="", user=None):
        """Apply ``delta`` to quantity, log a movement, and refresh status.

        Raises ``ValueError`` rather than letting a negative quantity reach
        the database. Returns the created :class:`StockMovement`.
        """
        new_quantity = self.quantity + delta
        if new_quantity < 0:
            raise ValueError("Stock quantity cannot become negative.")
        with transaction.atomic():
            self.quantity = new_quantity
            self.set_status()
            self.save()
            movement = StockMovement.objects.create(
                stock=self,
                change=delta,
                reason=reason,
                user=user,
            )
        return movement

    @classmethod
    def stock_report(cls):
        """Return a ``{status_value: count}`` map covering every status."""
        counts = {
            row["status"]: row["count"]
            for row in cls.objects.values("status").annotate(count=Count("id"))
        }
        return {status.value: counts.get(status.value, 0) for status in StockStatus}


class StockMovement(models.Model):
    """One signed quantity change on a stock item (audit trail)."""

    stock = models.ForeignKey(
        StockItem,
        on_delete=models.CASCADE,
        related_name="movements",
    )
    change = models.IntegerField(
        help_text="Signed change: positive for receipts, negative for issues.",
    )
    reason = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "stock movement"
        verbose_name_plural = "stock movements"

    def __str__(self):
        sign = "+" if self.change >= 0 else ""
        return f"{self.stock.sku} {sign}{self.change}"