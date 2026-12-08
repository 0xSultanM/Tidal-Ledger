from django.urls import path

from . import views_festivals

urlpatterns = [
    path("festivals/", views_festivals.festival_list, name="festival_list"),
    path(
        "festivals/new/",
        views_festivals.festival_create,
        name="festival_create",
    ),
    path(
        "festivals/<int:pk>/edit/",
        views_festivals.festival_edit,
        name="festival_edit",
    ),
    path(
        "festivals/<int:pk>/delete/",
        views_festivals.festival_delete,
        name="festival_delete",
    ),
    path(
        "festivals/suggest-campaign/",
        views_festivals.festival_suggest_campaign,
        name="festival_suggest_campaign",
    ),
]