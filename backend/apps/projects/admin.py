from django.contrib import admin

from apps.leads.admin import ReadOnly

from .models import ChangeRequest, Deliverable, Milestone, Project, SupportWindow, Task

for model in (Project, Milestone, Task, Deliverable, ChangeRequest, SupportWindow):
    admin.site.register(model, ReadOnly)
