from django.contrib import admin

from apps.audit.services import record

from . import models


class AuditedAdmin(admin.ModelAdmin):
    search_fields = ("name",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        record(
            "catalog.admin_saved",
            request=request,
            obj=obj,
            after={"changed_fields": form.changed_data},
        )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.Service)
class ServiceAdmin(AuditedAdmin):
    list_display = ("name", "pricing_model", "active")
    filter_horizontal = ("capabilities", "technologies")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(models.ServicePriceRule)
class PriceRuleAdmin(AuditedAdmin):
    list_display = ("service", "package", "currency", "min_amount", "max_amount")
    search_fields = ("service__name",)


for model in (
    models.Capability,
    models.Technology,
    models.DeliveryTemplate,
    models.ServicePackage,
):
    admin.site.register(model, AuditedAdmin)
