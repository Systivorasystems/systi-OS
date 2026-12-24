from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("crm/stages", api.StageViewSet, basename="stage")
router.register("crm/contacts", api.ContactViewSet, basename="contact")
router.register("crm/deals", api.DealViewSet, basename="deal")
router.register("crm/activities", api.ActivityViewSet, basename="activity")
urlpatterns = [path("crm/summary/", api.SummaryView.as_view(), name="crm-summary"), *router.urls]
