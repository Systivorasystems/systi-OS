from django.conf import settings
from django.db import models

from apps.common.models import BaseModel

USER = settings.AUTH_USER_MODEL


class Project(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        ON_HOLD = "on_hold"
        COMPLETED = "completed"
        CANCELLED = "cancelled"

    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="projects")
    # One project per deal: this is what stops duplicates.
    deal = models.OneToOneField("crm.Deal", on_delete=models.PROTECT, related_name="project")
    name = models.CharField(max_length=200)
    manager = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="managed_projects")
    members = models.ManyToManyField(USER, blank=True, related_name="projects")
    services = models.ManyToManyField("service_catalog.Service", blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    start_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    budget_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="PKR")
    acceptance_criteria = models.TextField(blank=True)
    completed_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.name


class Milestone(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="milestones")
    title = models.CharField(max_length=200)
    position = models.PositiveSmallIntegerField(default=0)
    due_date = models.DateField(null=True, blank=True)
    is_approved = models.BooleanField(default=False)
    approved_by = models.ForeignKey(
        USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("position", "created_at")

    def __str__(self):
        return self.title


class Task(BaseModel):
    class Status(models.TextChoices):
        TODO = "todo"
        IN_PROGRESS = "in_progress"
        BLOCKED = "blocked"
        REVIEW = "review"
        DONE = "done"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="tasks")
    milestone = models.ForeignKey(
        Milestone, null=True, blank=True, on_delete=models.PROTECT, related_name="tasks"
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    assignee = models.ForeignKey(
        USER, null=True, blank=True, on_delete=models.PROTECT, related_name="tasks"
    )
    status = models.CharField(max_length=11, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(max_length=6, choices=Priority.choices, default=Priority.NORMAL)
    due_date = models.DateField(null=True, blank=True)
    estimate_minutes = models.PositiveIntegerField(default=0)
    blocked_reason = models.CharField(max_length=300, blank=True)
    depends_on = models.ManyToManyField(
        "self", symmetrical=False, blank=True, related_name="blocks"
    )

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return self.title


class WorkLog(BaseModel):
    task = models.ForeignKey(Task, on_delete=models.PROTECT, related_name="work_logs")
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    worked_on = models.DateField()
    minutes = models.PositiveIntegerField()
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ("-worked_on", "-created_at")

    def __str__(self):
        return f"{self.task}: {self.minutes} min"


class Deliverable(BaseModel):
    class Status(models.TextChoices):
        SUBMITTED = "submitted"
        APPROVED = "approved"
        CHANGES_REQUESTED = "changes_requested"
        SUPERSEDED = "superseded"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="deliverables")
    title = models.CharField(max_length=200)
    url = models.URLField(max_length=500)
    status = models.CharField(max_length=17, choices=Status.choices, default=Status.SUBMITTED)
    feedback = models.TextField(blank=True)
    submitted_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    reviewed_by = models.ForeignKey(
        USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.title


class ChangeRequest(BaseModel):
    class Status(models.TextChoices):
        REQUESTED = "requested"
        APPROVED = "approved"
        REJECTED = "rejected"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="changes")
    title = models.CharField(max_length=200)
    description = models.TextField()
    extra_minutes = models.PositiveIntegerField(default=0)
    extra_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    decided_by = models.ForeignKey(
        USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.title


class SupportWindow(BaseModel):
    project = models.OneToOneField(Project, on_delete=models.PROTECT, related_name="support_window")
    starts_on = models.DateField()
    ends_on = models.DateField()
    scope = models.TextField()
    approved_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    def __str__(self):
        return f"{self.project}: {self.starts_on} to {self.ends_on}"
