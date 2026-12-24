from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("services", api.ServiceViewSet, basename="service")
router.register("capabilities", api.CapabilityViewSet)
router.register("technologies", api.TechnologyViewSet)
router.register("delivery-templates", api.DeliveryTemplateViewSet)
router.register("packages", api.PackageViewSet)
router.register("price-rules", api.PriceRuleViewSet)

urlpatterns = router.urls
