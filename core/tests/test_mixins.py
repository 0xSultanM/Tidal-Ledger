"""WP-0.7 role-gate tests: 01 §5 enforcement for CBVs and FBVs."""

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import path
from django.views import View

from accounts.models import Role
from core.mixins import RoleRequiredMixin, role_required
from core.tests.base import RoleTestCase

User = get_user_model()


class ManagerOnlyView(RoleRequiredMixin, View):
    allowed_roles = [Role.MANAGER]

    def get(self, request):
        return HttpResponse("manager-ok")


@role_required(Role.HR_FINANCE)
def hr_only_view(request):
    return HttpResponse("hr-ok")


urlpatterns = [
    path("manager-secret/", ManagerOnlyView.as_view(), name="manager_secret"),
    path("hr-secret/", hr_only_view, name="hr_secret"),
]


@override_settings(ROOT_URLCONF=__name__)
class RoleRequiredMixinTests(RoleTestCase):
    def test_anonymous_is_redirected_to_login_with_next(self):
        response = self.client.get("/manager-secret/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/manager-secret/")

    def test_wrong_role_gets_403(self):
        self.login_as(Role.SUPPORT)
        response = self.client.get("/manager-secret/")
        self.assertEqual(response.status_code, 403)

    def test_allowed_role_gets_200(self):
        self.login_as(Role.MANAGER)
        response = self.client.get("/manager-secret/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"manager-ok")

    def test_superuser_bypasses_role_check(self):
        superuser = User.objects.create_user(
            email="root@example.com",
            name="Root",
            password="StrongPass123!",
            role=Role.SUPPORT,
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(superuser)
        response = self.client.get("/manager-secret/")
        self.assertEqual(response.status_code, 200)

    def test_get_allowed_roles_is_inspectable(self):
        self.assertEqual(ManagerOnlyView().get_allowed_roles(), ["MANAGER"])

    def test_fbv_decorator_matches_cbv_rules(self):
        self.assertEqual(
            self.client.get("/hr-secret/").status_code, 302
        )
        self.login_as(Role.SUPPORT)
        self.assertEqual(
            self.client.get("/hr-secret/").status_code, 403
        )
        self.login_as(Role.HR_FINANCE)
        response = self.client.get("/hr-secret/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"hr-ok")


class RoleRequiredInitTests(TestCase):
    def test_roles_can_be_passed_at_as_view_time(self):
        view = ManagerOnlyView.as_view(allowed_roles=[Role.HR_FINANCE])
        self.assertEqual(view.view_initkwargs["allowed_roles"], [Role.HR_FINANCE])