"""Cron-facing worker routes (01 §2.5).

Mounted at the project root by ``core/urls.py``. The leaf name ``worker_run``
is flat (no namespace), matching ``poll`` / ``search`` so the central gating
map and route-coverage harness see the same key.

This endpoint is authenticated by ``X-Cron-Secret``, not by role; the
orchestrator registers it centrally with a secret-only exemption.
"""

from django.urls import path

from . import views_worker

urlpatterns = [
    path("worker/run/", views_worker.worker_run, name="worker_run"),
]