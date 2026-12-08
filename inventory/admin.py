"""Admin registration for inventory (WP-1.2)."""

from django.contrib import admin

from .models import StockItem, StockMovement


@admin.register(StockItem)
class StockItemAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "sku",
        "quantity",
        "reorder_level",
        "location",
        "status",
        "supplier",
    )
    list_filter = ("status", "location")
    search_fields = ("name", "sku", "location")
    autocomplete_fields = ("supplier",)
    readonly_fields = ("created_at", "updated_at")
    ordering = ("name", "sku")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("stock", "change", "reason", "user", "created_at")
    list_filter = ("created_at",)
    search_fields = ("stock__name", "stock__sku", "reason")
    autocomplete_fields = ("stock",)
    raw_id_fields = ("user",)
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"