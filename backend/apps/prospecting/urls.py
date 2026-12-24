from rest_framework.routers import SimpleRouter

from .api import SearchRunViewSet

router = SimpleRouter()
router.register("prospecting/search-runs", SearchRunViewSet, basename="search-run")
urlpatterns = router.urls
