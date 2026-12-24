from django.contrib import admin

from apps.leads.admin import ReadOnly

from .models import Client

admin.site.register(Client, ReadOnly)
