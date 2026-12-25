from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("proposal-templates", api.TemplateViewSet)
router.register("proposals", api.ProposalViewSet, basename="proposal")
router.register("proposal-versions", api.VersionViewSet, basename="proposal-version")
urlpatterns = router.urls
