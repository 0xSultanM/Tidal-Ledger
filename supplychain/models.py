"""Supply-chain schema (01 §4.3).

Suppliers (international importers and local vendors) plus the purchase orders
raised against them. ``SupplyOrderItem`` is the line table; a line may point at
an existing ``StockItem`` or describe a brand-new product via ``description``.
``receive_order()`` (stock increment + payable) lives in ``services.py`` and
lands in WP-1.7 — this module only carries the read-side tracking helpers.
"""

from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.utils import timezone


class SupplierKind(models.TextChoices):
    INTERNATIONAL = "INTERNATIONAL", "International"
    LOCAL_VENDOR = "LOCAL_VENDOR", "Local vendor"


class OrderKind(models.TextChoices):
    IMPORT = "IMPORT", "Import"
    LOCAL_VENDOR = "LOCAL_VENDOR", "Local vendor"


class OrderStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PLACED = "PLACED", "Placed"
    IN_TRANSIT = "IN_TRANSIT", "In transit"
    AT_CUSTOMS = "AT_CUSTOMS", "At customs"
    DELIVERED = "DELIVERED", "Delivered"
    CANCELLED = "CANCELLED", "Cancelled"


class Supplier(models.Model):
    """A vendor the business buys stock from."""

    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    country = models.CharField(max_length=60, default="Bangladesh")
    kind = models.CharField(
        max_length=20,
        choices=SupplierKind.choices,
        default=SupplierKind.LOCAL_VENDOR,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "supplier"
        verbose_name_plural = "suppliers"

    def __str__(self):
        return self.name


class SupplyOrder(models.Model):
    """A purchase order: import shipment or local-vendor order."""

    reference = models.CharField(
        max_length=30,
        unique=True,
        help_text="Human key, e.g. IMP-2026-014 / LOC-2026-003.",
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    kind = models.CharField(
        max_length=20,
        choices=OrderKind.choices,
        default=OrderKind.IMPORT,
    )
    region = models.CharField(
        max_length=40,
        blank=True,
        help_text="Delivery area for local-vendor orders (Dhaka, CTG, …).",
    )
    order_date = models.DateField(default=timezone.localdate)
    expected_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(
        max_length=20,
        choices=OrderStatus.choices,
        default=OrderStatus.DRAFT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-order_date", "-id"]
        verbose_name = "supply order"
        verbose_name_plural = "supply orders"

    def __str__(self):
        return f"{self.reference} — {self.supplier.name}"

    @property
    def item_total(self):
        """Sum of all line totals."""
        return sum(
            (item.line_total for item in self.items.all()),
            Decimal("0.00"),
        )

    @classmethod
    def next_reference(cls, kind, year):
        """Return the next free ``IMP-YYYY-NNN`` / ``LOC-YYYY-NNN`` reference."""
        prefixes = {
            OrderKind.IMPORT: "IMP",
            OrderKind.LOCAL_VENDOR: "LOC",
        }
        try:
            prefix = prefixes[kind]
        except KeyError as exc:
            raise ValueError(f"Unknown supply order kind: {kind!r}") from exc

        stem = f"{prefix}-{year}-"
        last = (
            cls.objects.filter(reference__startswith=stem)
            .order_by("-reference")
            .values_list("reference", flat=True)
            .first()
        )
        sequence = 1
        if last:
            try:
                sequence = int(last.rsplit("-", 1)[1]) + 1
            except (IndexError, ValueError):
                sequence = 1
        return f"{stem}{sequence:03d}"

    # -- read-side tracking helpers (views land in later waves) ------------
    @classmethod
    def track_incoming(cls):
        """Orders physically on the way: in transit or sitting at customs."""
        return cls.objects.filter(
            status__in=[OrderStatus.IN_TRANSIT, OrderStatus.AT_CUSTOMS]
        )

    @classmethod
    def track_pending(cls):
        """Orders placed but not yet shipped."""
        return cls.objects.filter(status=OrderStatus.PLACED)

    @classmethod
    def track_area_order(cls, region):
        """Orders for one delivery region (case-insensitive)."""
        return cls.objects.filter(region__iexact=region)

    @classmethod
    def monitor_stock(cls):
        """Active orders whose lines touch a low/out-of-stock item."""
        from inventory.models import StockStatus

        return cls.objects.filter(
            Q(items__stock_item__status__in=[
                StockStatus.LOW_STOCK,
                StockStatus.OUT_OF_STOCK,
            ])
        ).exclude(
            status__in=[OrderStatus.DELIVERED, OrderStatus.CANCELLED]
        ).distinct()


class SupplyOrderItem(models.Model):
    """One line on a supply order."""

    order = models.ForeignKey(
        SupplyOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    stock_item = models.ForeignKey(
        "inventory.StockItem",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="supply_order_items",
        help_text="Leave empty when ordering a brand-new product.",
    )
    description = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "supply order item"
        verbose_name_plural = "supply order items"

    def __str__(self):
        return f"{self.quantity} × {self.description}"

    @property
    def line_total(self):
        return self.quantity * self.unit_price