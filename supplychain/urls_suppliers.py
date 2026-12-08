from django.urls import path

from . import views_suppliers

urlpatterns = [
    path("suppliers/", views_suppliers.supplier_list, name="supplier_list"),
    path("suppliers/export.csv", views_suppliers.supplier_export, name="supplier_export"),
    # One URL name for create + edit keeps the W1 role/gating route map intact:
    # ``supplier_edit`` reverses to /suppliers/new/ without a pk and to
    # /suppliers/<pk>/edit/ with one.
    path("suppliers/new/", views_suppliers.supplier_edit, name="supplier_edit"),
    path("suppliers/<int:pk>/edit/", views_suppliers.supplier_edit, name="supplier_edit"),
]