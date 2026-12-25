from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("support/tickets", api.TicketViewSet, basename="ticket")
router.register("support/maintenance-plans", api.PlanViewSet, basename="maintenance-plan")
urlpatterns = router.urls
