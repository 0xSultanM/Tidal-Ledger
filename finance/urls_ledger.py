from django.urls import path

from . import views_ledger

urlpatterns = [
    path("", views_ledger.finance_overview, name="finance_overview"),
    path("ledger/", views_ledger.ledger_list, name="ledger_list"),
    path("ledger/new/", views_ledger.ledger_create, name="ledger_create"),
    path("ledger/export.csv", views_ledger.ledger_export, name="ledger_export"),
    path("cashflow/", views_ledger.cashflow, name="cashflow"),
]