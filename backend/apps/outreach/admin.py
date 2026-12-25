from django.contrib import admin

from apps.leads.admin import ReadOnly

from .models import Campaign, EmailTemplate, Message, Suppression

for model in (EmailTemplate, Campaign, Message, Suppression):
    admin.site.register(model, ReadOnly)
