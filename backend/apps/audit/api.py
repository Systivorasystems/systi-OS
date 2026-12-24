from rest_framework import serializers
from rest_framework.generics import ListAPIView

from apps.common.permissions import HasCode

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = "__all__"


class AuditLogList(ListAPIView):
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "audit.view_logs"}
