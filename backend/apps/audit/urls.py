from django.urls import path

from .api import AuditLogList

urlpatterns = [path("admin/audit-logs/", AuditLogList.as_view(), name="audit-logs")]
