from django.contrib import admin

from apps.leads.admin import ReadOnly

from .models import Expense, Invoice, Payment

for model in (Invoice, Payment, Expense):
    admin.site.register(model, ReadOnly)
