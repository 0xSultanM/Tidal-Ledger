from django.urls import path

from . import views_invoice

urlpatterns = [
    path("", views_invoice.invoice_list, name="invoice_list"),
    path("new/", views_invoice.invoice_create, name="invoice_create"),
    path("<int:pk>/", views_invoice.invoice_detail, name="invoice_detail"),
    path("<int:pk>/send/", views_invoice.invoice_send, name="invoice_send"),
    path("<int:pk>/void/", views_invoice.invoice_void, name="invoice_void"),
    path("<int:pk>/print/", views_invoice.invoice_print, name="invoice_print"),
]