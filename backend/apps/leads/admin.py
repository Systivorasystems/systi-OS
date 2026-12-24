from django.contrib import admin

from .models import Business, Lead, LeadEvidence, LeadSource


class ReadOnly(admin.ModelAdmin):
    """Changes go through the API, which checks duplicates and writes the audit log."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (Business, Lead, LeadEvidence):
    admin.site.register(model, ReadOnly)
admin.site.register(LeadSource)
