from datetime import timedelta

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.clients.models import Client, OnboardingItem
from apps.crm.models import Deal
from apps.proposals.services import today

from .models import Milestone, Project, SupportWindow, Task, WorkLog

SUPPORT_DAYS = 30
SUPPORT_SCOPE = (
    "Bug fixes on work delivered by Systivora. New features, change requests and "
    "third-party issues are not included."
)
ONBOARDING = (
    "Confirm billing details",
    "Confirm main contact and communication preferences",
    "Collect access requirements (no passwords in notes)",
    "Agree key dates",
    "Receive content and brand assets",
)


def _fail(field, message):
    raise ValidationError({field: [message]})


def visible_projects(user):
    projects = Project.objects.all()
    if user.has_code("projects.view_all"):
        return projects
    mine = Q(manager=user) | Q(members=user) | Q(tasks__assignee=user)
    return projects.filter(pk__in=Project.objects.filter(mine).values("pk"))


def lock_open(project_id):
    """Every change inside a project takes this lock first."""
    project = Project.objects.select_for_update().get(pk=project_id)
    if project.status in ("completed", "cancelled"):
        _fail("project", "This project is closed.")
    return project


@transaction.atomic
def create_from_deal(*, deal, data, request):
    """Returns (project, created). Repeating it returns the first project."""
    deal = Deal.objects.select_for_update(of=("self",)).select_related("stage").get(pk=deal.pk)
    if existing := Project.objects.filter(deal=deal).first():
        return existing, False
    if deal.stage.kind != "won" or not deal.client_id:
        _fail("deal", "Only a won deal can become a project.")
    client = Client.objects.get(pk=deal.client_id)
    services = list(deal.services.select_related("delivery_template"))
    templates = [s.delivery_template for s in services if s.delivery_template]
    data.setdefault("name", deal.title)
    data.setdefault("manager", request.user)
    data.setdefault("start_date", today())
    members = data.pop("members", [])
    project = Project.objects.create(
        deal=deal,
        client=client,
        budget_amount=deal.expected_value,
        currency=deal.currency,
        acceptance_criteria="\n".join(
            dict.fromkeys(t.acceptance_criteria for t in templates if t.acceptance_criteria)
        ),
        **data,
    )
    project.services.set(services)
    project.members.set(members)
    milestones = dict.fromkeys(str(m)[:200] for t in templates for m in t.milestones)
    for position, title in enumerate(milestones, start=1):
        Milestone.objects.create(project=project, title=title, position=position)
    for title in dict.fromkeys(str(c)[:200] for t in templates for c in t.checklist):
        Task.objects.create(project=project, title=title)
    for title in ONBOARDING:
        OnboardingItem.objects.get_or_create(client=client, title=title)
    record("project.created", request=request, obj=project, after={"deal": str(deal.pk)})
    return project, True


def check_task(project, task, attrs):
    """Rules for a new or changed task. `task` is None when creating."""

    def value(name, default=None):
        return attrs.get(name, getattr(task, name) if task else default)

    milestone = value("milestone")
    if milestone and milestone.project_id != project.pk:
        _fail("milestone", "This milestone belongs to another project.")
    if milestone and milestone.is_approved:
        _fail("milestone", "This milestone is already approved.")
    if "depends_on" in attrs:
        depends = attrs["depends_on"]
    else:
        depends = list(task.depends_on.all()) if task else []
    if any(other.project_id != project.pk for other in depends):
        _fail("depends_on", "Dependencies must be in the same project.")
    if task:
        seen, stack = set(), list(depends)
        while stack:
            other = stack.pop()
            if other.pk == task.pk:
                _fail("depends_on", "These dependencies form a loop.")
            if other.pk not in seen:
                seen.add(other.pk)
                stack.extend(other.depends_on.all())
    status = value("status", "todo")
    if status in ("in_progress", "review", "done") and any(d.status != "done" for d in depends):
        _fail("status", "Finish the tasks this one depends on first.")
    if status == "blocked" and not value("blocked_reason", "").strip():
        _fail("blocked_reason", "Say what is blocking the task.")
    if task and task.status == "done" and status != "done":
        if task.blocks.exclude(status="todo").exists():
            _fail("status", "Tasks that depend on this one have already started.")


@transaction.atomic
def approve_milestone(*, milestone, request):
    lock_open(milestone.project_id)
    milestone = Milestone.objects.get(pk=milestone.pk)
    if milestone.is_approved:
        return milestone
    if milestone.tasks.exclude(status="done").exists():
        _fail("milestone", "Finish its tasks first.")
    milestone.is_approved, milestone.approved_by = True, request.user
    milestone.approved_at = timezone.now()
    milestone.save()
    record("milestone.approved", request=request, obj=milestone)
    return milestone


@transaction.atomic
def complete(*, project, delivered_on, request):
    project = Project.objects.select_for_update().get(pk=project.pk)
    if project.status == "completed":
        return project
    project = lock_open(project.pk)
    delivered_on = delivered_on or today()
    if delivered_on > today() or delivered_on < project.start_date:
        _fail("delivered_on", "Use a date between the project start and today.")
    if project.tasks.exclude(status="done").exists():
        _fail("tasks", "All tasks must be done.")
    if project.milestones.filter(is_approved=False).exists():
        _fail("milestones", "All milestones must be approved.")
    if project.deliverables.exclude(status__in=("approved", "superseded")).exists():
        _fail("deliverables", "All deliverables must be approved.")
    if project.changes.filter(status="requested").exists():
        _fail("changes", "Decide the open change requests first.")
    project.status, project.completed_on = "completed", delivered_on
    project.save()
    terms = [
        s.delivery_template.support_terms
        for s in project.services.all()
        if s.delivery_template and s.delivery_template.support_terms
    ]
    SupportWindow.objects.create(
        project=project,
        starts_on=delivered_on,
        ends_on=delivered_on + timedelta(days=SUPPORT_DAYS),
        scope="\n".join(dict.fromkeys(terms)) or SUPPORT_SCOPE,
        approved_by=request.user,
    )
    record("project.completed", request=request, obj=project)
    return project


def health(project):
    now = today()
    open_tasks = project.tasks.exclude(status="done")
    estimate = project.tasks.aggregate(n=Sum("estimate_minutes"))["n"] or 0
    estimate += (
        project.changes.filter(status="approved").aggregate(n=Sum("extra_minutes"))["n"] or 0
    )
    logged = WorkLog.objects.filter(task__project=project).aggregate(n=Sum("minutes"))["n"] or 0
    result = {
        "overdue_tasks": open_tasks.filter(due_date__lt=now).count(),
        "blocked_tasks": open_tasks.filter(status="blocked").count(),
        "overdue_milestones": project.milestones.filter(
            is_approved=False, due_date__lt=now
        ).count(),
        "approved_changes": project.changes.filter(status="approved").count(),
        "estimate_minutes": estimate,
        "logged_minutes": logged,
        "past_due_date": bool(
            project.status == "active" and project.due_date and project.due_date < now
        ),
    }
    result["at_risk"] = bool(
        result["overdue_tasks"]
        or result["blocked_tasks"]
        or result["overdue_milestones"]
        or result["past_due_date"]
        or (estimate and logged > estimate)
    )
    return result
