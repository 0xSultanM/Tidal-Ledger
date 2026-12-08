from django.urls import path

from . import views_orders

urlpatterns = [
    path("orders/", views_orders.order_list, name="order_list"),
    path("orders/new/", views_orders.order_create, name="order_create"),
    path("orders/<int:pk>/", views_orders.order_detail, name="order_detail"),
    path("orders/<int:pk>/status/", views_orders.order_status, name="order_status"),
    path("orders/<int:pk>/receive/", views_orders.order_receive, name="order_receive"),
]