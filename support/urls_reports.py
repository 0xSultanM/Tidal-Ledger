"""Support report routes (WP-4.4). Included by ``support/urls.py`` at
``/support/reports/`` and inheriting the ``support`` namespace:

* ``support:reports_support``        → ``/support/reports/``
* ``support:reports_support_export`` → ``/support/reports/export.csv``
"""

from django.urls import path

from . import views_reports

urlpatterns = [
    path("", views_reports.reports_support, name="reports_support"),
    path(
        "export.csv",
        views_reports.reports_support_export,
        name="reports_support_export",
    ),
]