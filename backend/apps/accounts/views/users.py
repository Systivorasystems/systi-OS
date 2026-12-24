from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveUpdateAPIView

from apps.accounts.models import Role, User
from apps.accounts.serializers.users import RoleSerializer, UserSerializer
from apps.accounts.services.users import save_user
from apps.common.permissions import HasCode


class UserBase:
    queryset = User.objects.prefetch_related("roles").order_by("email")
    serializer_class = UserSerializer
    permission_classes = [HasCode]
    required_codes = {
        "GET": "accounts.view_users",
        "POST": "accounts.manage_users",
        "PATCH": "accounts.manage_users",
    }

    def perform_create(self, serializer):
        serializer.instance = save_user(request=self.request, data=serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = save_user(
            request=self.request, data=serializer.validated_data, user=serializer.instance
        )


class UserList(UserBase, ListCreateAPIView):
    pass


class UserDetail(UserBase, RetrieveUpdateAPIView):
    http_method_names = ["get", "patch", "head", "options"]


class RoleList(ListAPIView):
    queryset = Role.objects.prefetch_related("permissions")
    serializer_class = RoleSerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "accounts.view_users"}
