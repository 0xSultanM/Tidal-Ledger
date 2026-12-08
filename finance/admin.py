"""Admin configuration for the finance app (WP-1.3)."""

from django.contrib import admin

from .models import (
    Budget,
    Employee,
    Invoice,
    InvoiceLine,
    LedgerEntry,
    Payable,
    PayrollRun,
    Receivable,
)


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = (
        "date",
        "type",
        "amount",
        "is_inflow",
        "counterparty",
        "description",
    )
    list_filter = ("type", "date")
    search_fields = ("description", "counterparty")
    date_hierarchy = "date"
    list_select_related = ("payable", "receivable", "payroll_run", "user")
    readonly_fields = ("created_at", "updated_at")

    @admin.display(boolean=True, description="Inflow")
    def is_inflow(self, obj):
        return obj.is_inflow


@admin.register(Payable)
class PayableAdmin(admin.ModelAdmin):
    list_display = ("supplier", "amount", "due_date", "status", "aging_days")
    list_filter = ("status", "due_date")
    search_fields = ("supplier__name",)
    date_hierarchy = "due_date"
    list_select_related = ("supplier",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Days overdue")
    def aging_days(self, obj):
        return obj.aging_days()


@admin.register(Receivable)
class ReceivableAdmin(admin.ModelAdmin):
    list_display = ("customer", "amount", "due_date", "status", "aging_days")
    list_filter = ("status", "due_date")
    search_fields = ("customer__name", "customer__company")
    date_hierarchy = "due_date"
    list_select_related = ("customer",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Days overdue")
    def aging_days(self, obj):
        return obj.aging_days()


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0
    fields = ("stock_item", "description", "quantity", "unit_price", "line_total")
    readonly_fields = ("line_total",)

    @admin.display(description="Line total")
    def line_total(self, obj):
        return obj.line_total


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "customer", "issued_on", "due_on", "total", "status")
    list_filter = ("status", "issued_on", "due_on")
    search_fields = ("number", "customer__name", "customer__company")
    date_hierarchy = "issued_on"
    list_select_related = ("customer",)
    readonly_fields = ("created_at", "updated_at")
    inlines = (InvoiceLineInline,)

    @admin.display(description="Total")
    def total(self, obj):
        return obj.total


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("name", "designation", "phone", "email", "basic_salary", "is_active")
    list_filter = ("is_active", "designation")
    search_fields = ("name", "designation", "email", "phone")
    date_hierarchy = "joined_on"
    readonly_fields = ("created_at", "updated_at")


@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    list_display = (
        "employee",
        "period_month",
        "period_year",
        "gross",
        "deduction",
        "net",
        "status",
    )
    list_filter = ("status", "period_year", "period_month")
    search_fields = ("employee__name",)
    list_select_related = ("employee",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Net pay")
    def net(self, obj):
        return obj.net


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ("category", "year", "month", "amount")
    list_filter = ("year", "month", "category")
    search_fields = ("category",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(InvoiceLine)
class InvoiceLineAdmin(admin.ModelAdmin):
    list_display = ("invoice", "description", "quantity", "unit_price", "line_total")
    list_filter = ("invoice__status",)
    search_fields = ("description", "invoice__number")
    list_select_related = ("invoice", "stock_item")
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Line total")
    def line_total(self, obj):
        return obj.line_total