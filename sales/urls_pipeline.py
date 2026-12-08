from django.urls import path

from . import views_pipeline

urlpatterns = [
    path("pipeline/", views_pipeline.pipeline, name="pipeline"),
    path("new/", views_pipeline.opportunity_create, name="opportunity_create"),
    path("analytics/", views_pipeline.sales_analytics, name="sales_analytics"),
    path(
        "customers/<int:pk>/history/",
        views_pipeline.customer_history,
        name="customer_history",
    ),
    path("<int:pk>/", views_pipeline.opportunity_detail, name="opportunity_detail"),
    path("<int:pk>/stage/", views_pipeline.opportunity_stage, name="opportunity_stage"),
    path(
        "<int:pk>/follow-up/",
        views_pipeline.opportunity_follow_up,
        name="opportunity_follow_up",
    ),
]