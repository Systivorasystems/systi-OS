from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("clients", api.ClientViewSet, basename="client")
router.register("client-onboarding", api.OnboardingViewSet, basename="onboarding")
router.register("client-documents", api.ClientDocumentViewSet, basename="client-document")
urlpatterns = router.urls
