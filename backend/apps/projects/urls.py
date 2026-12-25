from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("projects", api.ProjectViewSet, basename="project")
router.register("tasks", api.TaskViewSet, basename="task")
router.register("milestones", api.MilestoneViewSet, basename="milestone")
router.register("deliverables", api.DeliverableViewSet, basename="deliverable")
router.register("change-requests", api.ChangeRequestViewSet, basename="change-request")
urlpatterns = router.urls
