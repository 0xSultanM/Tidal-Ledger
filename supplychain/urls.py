"""Supply-chain URLconf — includes feature URL modules only."""

from django.urls import include, path

app_name = "supplychain"

urlpatterns = [
    path("", include("supplychain.urls_orders")),
    path("", include("supplychain.urls_import")),
    path("", include("supplychain.urls_suppliers")),
    path("", include("supplychain.urls_monitor")),
]