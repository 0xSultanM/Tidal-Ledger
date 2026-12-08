"""Admin for the automation schema — WP-1.4."""

from django.contrib import admin

from .models import (
    AutomationRule,
    Campaign,
    FestivalEvent,
    NotificationJob,
    RecipientLog,
)


@admin.register(FestivalEvent)
class FestivalEventAdmin(admin.ModelAdmin):
    list_display = ("name", "date", "kind", "greeting_tag", "remind_before_days")
    list_filter = ("kind",)
    search_fields = ("name", "greeting_tag")
    date_hierarchy = "date"


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "channel",
        "status",
        "festival",
        "scheduled_at",
        "sent_count",
        "failed_count",
    )
    list_filter = ("channel", "status")
    search_fields = ("name", "subject", "body_template")
    raw_id_fields = ("festival", "created_by")


@admin.register(AutomationRule)
class AutomationRuleAdmin(admin.ModelAdmin):
    list_display = ("type", "is_active", "campaign", "festival", "created_at")
    list_filter = ("type", "is_active")
    raw_id_fields = ("campaign", "festival")


@admin.register(NotificationJob)
class NotificationJobAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "campaign", "status", "created_at", "updated_at")
    list_filter = ("status", "kind")
    search_fields = ("kind", "error_text")
    raw_id_fields = ("campaign",)


@admin.register(RecipientLog)
class RecipientLogAdmin(admin.ModelAdmin):
    list_display = ("id", "job", "email", "ok", "created_at")
    list_filter = ("ok",)
    search_fields = ("email", "error")
    raw_id_fields = ("job",)