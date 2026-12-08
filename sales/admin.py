"""Admin configuration for the sales app (WP-1.3)."""

from django.contrib import admin

from .models import SalesOpportunity, StageEvent


class StageEventInline(admin.TabularInline):
    model = StageEvent
    extra = 0
    fields = ("from_stage", "to_stage", "user", "created_at")
    readonly_fields = ("from_stage", "to_stage", "user", "created_at")
    can_delete = False


@admin.register(SalesOpportunity)
class SalesOpportunityAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "customer",
        "amount",
        "stage",
        "expected_close_date",
        "owner",
        "closed_at",
    )
    list_filter = ("stage", "expected_close_date", "owner")
    search_fields = ("title", "customer__name", "customer__company", "owner__email")
    date_hierarchy = "expected_close_date"
    list_select_related = ("customer", "owner")
    readonly_fields = ("closed_at", "created_at", "updated_at")
    inlines = (StageEventInline,)


@admin.register(StageEvent)
class StageEventAdmin(admin.ModelAdmin):
    list_display = ("opportunity", "from_stage", "to_stage", "user", "created_at")
    list_filter = ("from_stage", "to_stage", "created_at")
    search_fields = ("opportunity__title", "user__email")
    date_hierarchy = "created_at"
    list_select_related = ("opportunity", "user")
    readonly_fields = ("created_at", "updated_at")