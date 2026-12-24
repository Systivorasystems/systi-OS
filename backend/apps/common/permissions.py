from rest_framework.permissions import BasePermission


class HasCode(BasePermission):
    """Views declare `required_codes = {"GET": "module.action"}`. Unlisted methods are denied."""

    def has_permission(self, request, view):
        code = view.required_codes.get("GET" if request.method == "HEAD" else request.method)
        if request.method == "OPTIONS":
            return bool(request.user and request.user.is_authenticated)
        return bool(code and request.user.is_authenticated and request.user.has_code(code))

    def has_object_permission(self, request, view, obj):
        # Only a superuser may change a superuser account.
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        return request.user.is_superuser or not getattr(obj, "is_superuser", False)
