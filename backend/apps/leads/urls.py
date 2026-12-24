from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("leads", api.LeadViewSet, basename="lead")
router.register("lead-sources", api.SourceViewSet)
urlpatterns = router.urls
