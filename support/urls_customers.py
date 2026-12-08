"""Customer directory / 360 URL module (WP-3.6).

Mounted at ``/support/`` by ``support/urls.py``.  The 02 §2.2 S4/M12 routes
are ``/customers/`` and ``/customers/<id>/`` inside the support app prefix.
"""

from django.urls import path

from . import views_customers

urlpatterns = [
    path("customers/", views_customers.customer_list, name="customer_list"),
    path(
        "customers/export.csv",
        views_customers.customer_export,
        name="customer_export",
    ),
    path(
        "customers/<int:pk>/",
        views_customers.customer_detail,
        name="customer_detail",
    ),
]