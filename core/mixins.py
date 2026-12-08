"""Role-based access control for class-based and function-based views (01 §5).

``RoleRequiredMixin`` is the single enforcement point for page-level role
isolation. It is deliberately coarse: a view names the roles allowed to open
it, anonymous visitors are sent to the login page with a safe ``next`` path,
and an authenticated user with the wrong role gets a 403 instead of a
redirect (hidden links are not the defence; the view is).

Usage::

    class PayrollView(RoleRequiredMixin, TemplateView):
        allowed_roles = [Role.MANAGER, Role.HR_FINANCE]
        template_name = "finance/payroll.html"

    @role_required(Role.MANAGER, Role.HR_FINANCE)
    def payroll_stub(request):
        ...

``is_superuser`` bypasses the role check (break-glass/admin access). The
allowed roles may be ``accounts.Role`` members or plain strings; both compare
equal because ``Role`` is a ``str`` subclass.
"""

from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def _has_role(user, allowed_roles):
    """Return True when ``user`` is a superuser or holds an allowed role."""
    return user.is_superuser or str(getattr(user, "role", "")) in allowed_roles


class RoleRequiredMixin:
    """Gate a CBV on ``allowed_roles``; anonymous users are redirected."""

    allowed_roles = ()
    redirect_field_name = "next"

    def __init__(self, *args, allowed_roles=None, redirect_field_name=None, **kwargs):
        # Also accept the roles at construction time for one-off ``as_view()``
        # wiring: ``View.as_view(allowed_roles=[...])``.
        if allowed_roles is not None:
            self.allowed_roles = allowed_roles
        if redirect_field_name is not None:
            self.redirect_field_name = redirect_field_name
        super().__init__(*args, **kwargs)

    def get_allowed_roles(self):
        """Return the allowed role values as strings (inspection/tests)."""
        return [str(role) for role in self.allowed_roles]

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(
                request.get_full_path(),
                settings.LOGIN_URL,
                self.redirect_field_name,
            )
        if not _has_role(request.user, set(self.get_allowed_roles())):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


def role_required(*allowed_roles):
    """FBV equivalent of :class:`RoleRequiredMixin` (same redirect/403 rules)."""

    allowed = {str(role) for role in allowed_roles}

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
            if not _has_role(request.user, allowed):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator