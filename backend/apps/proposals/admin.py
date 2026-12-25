from django.contrib import admin

from apps.leads.admin import ReadOnly

from .models import Proposal, ProposalTemplate, ProposalVersion

for model in (ProposalTemplate, Proposal, ProposalVersion):
    admin.site.register(model, ReadOnly)
