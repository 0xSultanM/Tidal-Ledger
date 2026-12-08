"""Sales report routes (WP-4.4). Included by ``sales/urls.py`` at
``/sales/reports/`` and inheriting the ``sales`` namespace:

* ``sales:reports_sales``        → ``/sales/reports/``
* ``sales:reports_sales_export`` → ``/sales/reports/export.csv``
"""

from django.urls import path

from . import views_reports

urlpatterns = [
    path("", views_reports.reports_sales, name="reports_sales"),
    path(
        "export.csv",
        views_reports.reports_sales_export,
        name="reports_sales_export",
    ),
]