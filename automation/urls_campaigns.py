from django.urls import path

from . import views_campaigns

urlpatterns = [
    path("campaigns/", views_campaigns.campaign_list, name="campaign_list"),
    path("campaigns/new/", views_campaigns.campaign_create, name="campaign_create"),
    path(
        "campaigns/<int:pk>/edit/",
        views_campaigns.campaign_edit,
        name="campaign_edit",
    ),
    path(
        "campaigns/<int:pk>/queue/",
        views_campaigns.campaign_queue,
        name="campaign_queue",
    ),
    path(
        "segment/preview.json",
        views_campaigns.segment_preview,
        name="segment_preview",
    ),
]