"""Central role-route enforcement (01 §5).

Registered right after ``AuthenticationMiddleware``.  For signed-in users it
resolves the URL name and consults :mod:`core.gating`; a role outside the
allow-list receives an immediate 403.  Anonymous requests pass through so each
view's normal ``login_required`` redirect (``/login/?next=…``) still wins.

Superusers bypass the map (break-glass/admin access), matching
``RoleRequiredMixin``.  Views do not need to be edited: adding a route to
``ROLE_ROUTES`` is the whole change.
"""

from django.core.exceptions import PermissionDenied
from django.urls import Resolver404, resolve

from .gating import allowed_roles


class RoleRouteMiddleware:
    """Deny authenticated users outside ``ROLE_ROUTES[url_name]``."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not user.is_superuser:
            match = getattr(request, "resolver_match", None)
            if match is None:
                try:
                    match = resolve(request.path_info)
                except Resolver404:
                    match = None  # let Django's normal 404 handling answer

            if match is not None:
                roles = allowed_roles(match)
                role = str(getattr(user, "role", ""))
                if roles is not None and role not in roles:
                    raise PermissionDenied(
                        f"Role {role or 'unknown'} cannot open "
                        f"{match.url_name or match.view_name or request.path}."
                    )

        return self.get_response(request)