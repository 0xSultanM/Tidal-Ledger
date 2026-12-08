"""Admin registration for supplychain (WP-1.2)."""

from django.contrib import admin

from .models import Supplier, SupplyOrder, SupplyOrderItem


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "contact_person",
        "phone",
        "country",
        "kind",
        "is_active",
    )
    list_filter = ("kind", "is_active", "country")
    search_fields = ("name", "contact_person", "phone", "email")
    readonly_fields = ("created_at", "updated_at")
    ordering = ("name",)


class SupplyOrderItemInline(admin.TabularInline):
    model = SupplyOrderItem
    extra = 0
    autocomplete_fields = ("stock_item",)
    fields = ("stock_item", "description", "quantity", "unit_price")


@admin.register(SupplyOrder)
class SupplyOrderAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "supplier",
        "kind",
        "region",
        "order_date",
        "expected_date",
        "status",
        "amount",
    )
    list_filter = ("kind", "status", "region")
    search_fields = ("reference", "supplier__name", "region")
    autocomplete_fields = ("supplier",)
    inlines = (SupplyOrderItemInline,)
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "order_date"
    ordering = ("-order_date", "-id")


@admin.register(SupplyOrderItem)
class SupplyOrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "stock_item",
        "description",
        "quantity",
        "unit_price",
        "line_total_display",
    )
    list_filter = ("order__kind",)
    search_fields = ("order__reference", "description", "stock_item__name")
    autocomplete_fields = ("order", "stock_item")
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Line total")
    def line_total_display(self, obj):
        return obj.line_total