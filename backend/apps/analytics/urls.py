from django.urls import path

from . import api

urlpatterns = [
    path("analytics/", api.ReportListView.as_view(), name="analytics-list"),
    path("analytics/<slug:name>/", api.ReportView.as_view(), name="analytics-report"),
]
