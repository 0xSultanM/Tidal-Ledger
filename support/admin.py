"""Admin for the support (CRM) schema — WP-1.4."""

from django.contrib import admin

from .models import Customer, Ticket, TicketMessage


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "email", "phone", "area", "since", "is_active")
    list_filter = ("is_active", "area")
    search_fields = ("name", "company", "email", "phone")
    date_hierarchy = "since"
    ordering = ("name",)


class TicketMessageInline(admin.TabularInline):
    model = TicketMessage
    extra = 0
    fields = ("sender_user", "body", "is_internal_note", "created_at")
    readonly_fields = ("created_at",)


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "customer",
        "source",
        "status",
        "priority",
        "assigned_to",
        "created_at",
    )
    list_filter = ("source", "status", "priority")
    search_fields = ("title", "description", "customer__name", "customer__email")
    date_hierarchy = "created_at"
    raw_id_fields = ("customer", "assigned_to", "created_by")
    inlines = (TicketMessageInline,)


@admin.register(TicketMessage)
class TicketMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "ticket", "sender_user", "is_internal_note", "created_at")
    list_filter = ("is_internal_note",)
    search_fields = ("body", "ticket__title", "ticket__customer__name")
    raw_id_fields = ("ticket", "sender_user")