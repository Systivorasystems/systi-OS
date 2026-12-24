from django.contrib import admin

from .models import AuditFinding, ServiceMatch, WebsiteAudit


class ReadOnly:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class FindingInline(ReadOnly, admin.TabularInline):
    model = AuditFinding


class MatchInline(ReadOnly, admin.TabularInline):
    model = ServiceMatch


@admin.register(WebsiteAudit)
class WebsiteAuditAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ("url", "status", "pages_checked", "created_at")
    list_filter = ("status",)
    inlines = [FindingInline, MatchInline]
