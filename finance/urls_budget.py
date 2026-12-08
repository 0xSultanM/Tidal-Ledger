from django.urls import path

from . import views_budget

urlpatterns = [
    path("", views_budget.budget_list, name="budget_list"),
    path("<int:pk>/edit/", views_budget.budget_edit, name="budget_edit"),
]