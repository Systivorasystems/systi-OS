from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api, public

router = SimpleRouter()
router.register("outreach/templates", api.TemplateViewSet)
router.register("outreach/campaigns", api.CampaignViewSet, basename="campaign")
router.register("outreach/messages", api.MessageViewSet, basename="message")
router.register("outreach/suppressions", api.SuppressionViewSet)
urlpatterns = [
    path("outreach/unsubscribe/<str:token>/", public.unsubscribe, name="unsubscribe"),
    path("outreach/webhooks/email/", public.email_webhook, name="email-webhook"),
    *router.urls,
]
