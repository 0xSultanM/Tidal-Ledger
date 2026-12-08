from django.urls import path

from . import views_aging

urlpatterns = [
    path("payables/", views_aging.payable_list, name="payable_list"),
    path(
        "payables/<int:pk>/mark-paid/",
        views_aging.payable_mark_paid,
        name="payable_mark_paid",
    ),
    path("receivables/", views_aging.receivable_list, name="receivable_list"),
    path(
        "receivables/<int:pk>/mark-paid/",
        views_aging.receivable_mark_paid,
        name="receivable_mark_paid",
    ),
    path(
        "receivables/<int:pk>/remind/",
        views_aging.receivable_remind,
        name="receivable_remind",
    ),
    path("aging/data/", views_aging.aging_data, name="aging_data"),
]