from django.contrib import admin

from apps.leads.admin import ReadOnly

from .models import MaintenancePlan, Ticket

for model in (MaintenancePlan, Ticket):
    admin.site.register(model, ReadOnly)
