from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", include("apps.common.urls")),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/v1/", include("apps.organization.urls")),
    path("api/v1/", include("apps.service_catalog.urls")),
    path("api/v1/", include("apps.leads.urls")),
    path("api/v1/", include("apps.prospecting.urls")),
    path("api/v1/", include("apps.website_audit.urls")),
    path("api/v1/", include("apps.crm.urls")),
    path("api/v1/", include("apps.clients.urls")),
    path("api/v1/", include("apps.outreach.urls")),
    path("api/v1/", include("apps.proposals.urls")),
    path("api/v1/", include("apps.projects.urls")),
    path("api/v1/", include("apps.finance.urls")),
    path("api/v1/", include("apps.support.urls")),
    path("api/v1/", include("apps.knowledge.urls")),
    path("api/v1/", include("apps.ai.urls")),
    path("api/v1/", include("apps.analytics.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
]
