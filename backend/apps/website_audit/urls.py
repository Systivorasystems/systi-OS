from rest_framework.routers import SimpleRouter

from .api import WebsiteAuditViewSet

router = SimpleRouter()
router.register("website-audits", WebsiteAuditViewSet, basename="website-audit")
urlpatterns = router.urls
