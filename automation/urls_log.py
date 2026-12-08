from django.urls import path

from . import views_log

urlpatterns = [
    path("log/", views_log.log_list, name="log_list"),
    path("log/export.csv", views_log.log_export, name="log_export"),
]