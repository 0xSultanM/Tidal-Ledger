from django.urls import include, path

from . import views, views_global

urlpatterns = [
    path("_poll/", views_global.poll, name="poll"),
    path("search/", views.search, name="search"),
    path("import/", include("core.urls_import")),
]