from django.urls import path

from . import views_home

urlpatterns = [
    path("", views_home.home, name="home_view"),
    # Global alert badge (01 §6.1). ``badges.json`` is the non-shadowed alias
    # used by the badge markup until core/ removes its W1 ``_poll/`` stub.
    path("_poll/", views_home.poll, name="poll"),
    path("_poll/badges.json", views_home.poll, name="poll_badges"),
]