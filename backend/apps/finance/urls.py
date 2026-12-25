from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("finance/invoices", api.InvoiceViewSet, basename="invoice")
router.register("finance/payments", api.PaymentViewSet)
router.register("finance/expenses", api.ExpenseViewSet, basename="expense")
urlpatterns = [
    path("finance/summary/", api.SummaryView.as_view(), name="finance-summary"),
    *router.urls,
]
