from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("ai/requests", api.AIRequestViewSet, basename="ai-request")
urlpatterns = [
    path("ai/ask/", api.AskView.as_view(), name="ai-ask"),
    path("ai/lead-brief/", api.LeadBriefView.as_view(), name="ai-lead-brief"),
    *router.urls,
]
