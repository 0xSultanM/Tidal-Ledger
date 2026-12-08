from django.urls import path

from . import views_stock

urlpatterns = [
    path("", views_stock.stock_list, name="stock_list"),
    path("new/", views_stock.stock_create, name="stock_create"),
    path("import/", views_stock.stock_import, name="stock_import"),
    path("export.csv", views_stock.stock_export, name="stock_export"),
    path("report/", views_stock.stock_report, name="stock_report"),
    path("<int:pk>/", views_stock.stock_detail, name="stock_detail"),
    path("<int:pk>/adjust/", views_stock.stock_adjust, name="stock_adjust"),
]