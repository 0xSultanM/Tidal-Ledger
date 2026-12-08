from django.urls import path

from . import views_api

urlpatterns = [
    path("api/dashboard/summary.json", views_api.summary, name="api_summary"),
    path("api/dashboard/stock.json", views_api.stock, name="api_stock"),
    path("api/dashboard/incoming.json", views_api.incoming, name="api_incoming"),
    path("api/dashboard/cashflow.json", views_api.cashflow, name="api_cashflow"),
    path("api/dashboard/funnel.json", views_api.funnel, name="api_funnel"),
    path("api/dashboard/leads.json", views_api.leads, name="api_leads"),
    path("api/dashboard/tickets.json", views_api.tickets, name="api_tickets"),
    path("api/dashboard/festivals.json", views_api.festivals, name="api_festivals"),
]