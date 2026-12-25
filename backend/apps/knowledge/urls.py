from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("knowledge/articles", api.ArticleViewSet, basename="article")
urlpatterns = router.urls
