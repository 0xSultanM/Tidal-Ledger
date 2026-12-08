"""Finance report routes (WP-4.4). Included by ``finance/urls.py`` at
``/finance/reports/`` and inheriting the ``finance`` namespace:

* ``finance:reports_finance``        → ``/finance/reports/``
* ``finance:reports_finance_export`` → ``/finance/reports/export.csv``
"""

from django.urls import path

from . import views_reports

urlpatterns = [
    path("", views_reports.reports_finance, name="reports_finance"),
    path(
        "export.csv",
        views_reports.reports_finance_export,
        name="reports_finance_export",
    ),
]