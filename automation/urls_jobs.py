from django.urls import path

from . import views_jobs

urlpatterns = [
    path("jobs/", views_jobs.job_list, name="job_list"),
    path("jobs/<int:pk>/", views_jobs.job_detail, name="job_detail"),
]