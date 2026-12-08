from django.urls import path

from . import views_auth

urlpatterns = [
    path("login/", views_auth.login_view, name="auth_login"),
    path("logout/", views_auth.logout_view, name="auth_logout"),
    path("signup/", views_auth.signup_view, name="auth_signup"),
    path("account/profile/", views_auth.profile_view, name="profile_edit"),
    # Password reset — Django's built-in views, project templates + URLs.
    path(
        "password-reset/",
        views_auth.password_reset_view,
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        views_auth.password_reset_done_view,
        name="password_reset_done",
    ),
    path(
        "reset/done/",
        views_auth.password_reset_complete_view,
        name="password_reset_complete",
    ),
    path(
        "reset/<uidb64>/<token>/",
        views_auth.password_reset_confirm_view,
        name="password_reset_confirm",
    ),
]