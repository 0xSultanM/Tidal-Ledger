"""Finance URLconf — includes feature URL modules only (03 §2.2)."""

from django.urls import include, path

app_name = "finance"

urlpatterns = [
    path("", include("finance.urls_ledger")),
    path("", include("finance.urls_import")),
    path("", include("finance.urls_aging")),
    path("payroll/", include("finance.urls_payroll")),
    path("budgets/", include("finance.urls_budget")),
    path("invoices/", include("finance.urls_invoice")),
    # Financial report (WP-4.4) at /finance/reports/.
    path("reports/", include("finance.urls_reports")),
]