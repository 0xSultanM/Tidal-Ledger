from django.urls import path

from . import views_rules

urlpatterns = [
    path("rules/", views_rules.rule_list, name="rule_list"),
    path("rules/new/", views_rules.rule_create, name="rule_create"),
    path("rules/<int:pk>/edit/", views_rules.rule_edit, name="rule_edit"),
    path("rules/<int:pk>/toggle/", views_rules.rule_toggle, name="rule_toggle"),
    path("rules/<int:pk>/run/", views_rules.rule_run, name="rule_run"),
]