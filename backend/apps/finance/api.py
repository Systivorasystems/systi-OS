from django.db import transaction
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.common.permissions import HasCode
from apps.projects.api import _filtered

from . import pdf, serializers, services
from .models import Expense, Invoice, Payment


def _valid(serializer_class, request):
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class FinancePermission:
    permission_classes = [HasCode]
    required_codes = {"GET": "finance.view", "POST": "finance.manage", "PATCH": "finance.manage"}
    http_method_names = ["get", "post", "patch", "head", "options"]


class InvoiceViewSet(
    FinancePermission,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.InvoiceSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Invoice.objects.none()
        invoices = Invoice.objects.prefetch_related("lines")
        if self.request.query_params.get("overdue") == "true":
            invoices = services.overdue(invoices)
        if status := self.request.query_params.get("status"):
            invoices = invoices.filter(status=status)
        return _filtered(self.request, invoices, "client", "project")

    def _respond(self, invoice, status=200):
        invoice = Invoice.objects.prefetch_related("lines").get(pk=invoice.pk)
        return Response(self.get_serializer(invoice).data, status=status)

    def _save(self, request, invoice):
        serializer = self.get_serializer(invoice, data=request.data, partial=bool(invoice))
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        lines = data.pop("lines", None)
        return services.save_invoice(invoice=invoice, data=data, lines=lines, request=request)

    def create(self, request):
        return self._respond(self._save(request, None), 201)

    def partial_update(self, request, pk=None):
        return self._respond(self._save(request, self.get_object()))

    @extend_schema(request=None, responses=serializers.InvoiceSerializer)
    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        return self._respond(services.issue(invoice=self.get_object(), request=request))

    @extend_schema(request=serializers.ReasonSerializer, responses=serializers.InvoiceSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        data = _valid(serializers.ReasonSerializer, request)
        invoice = services.void(invoice=self.get_object(), request=request, **data)
        return self._respond(invoice)

    @extend_schema(methods=["get"], responses=serializers.InvoicePaymentSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=serializers.InvoicePaymentSerializer,
        responses=serializers.InvoicePaymentSerializer,
    )
    @action(detail=True, methods=["get", "post"])
    def payments(self, request, pk=None):
        invoice = self.get_object()
        if request.method == "GET":
            items = invoice.payments.all()
            return Response(serializers.InvoicePaymentSerializer(items, many=True).data)
        data = dict(_valid(serializers.InvoicePaymentSerializer, request))
        key = data.pop("idempotency_key")
        payment, created = services.add_payment(
            invoice=invoice, key=key, data=data, request=request
        )
        body = serializers.InvoicePaymentSerializer(payment).data
        return Response(body, status=201 if created else 200)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True)
    def pdf(self, request, pk=None):
        invoice = self.get_object()
        response = HttpResponse(pdf.build(invoice), content_type="application/pdf")
        name = invoice.number or "draft-invoice"
        response["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
        record("invoice.exported", request=request, obj=invoice)
        return response


class PaymentViewSet(FinancePermission, viewsets.GenericViewSet):
    queryset = Payment.objects.all()
    serializer_class = serializers.InvoicePaymentSerializer

    @extend_schema(
        request=serializers.ReasonSerializer, responses=serializers.InvoicePaymentSerializer
    )
    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        data = _valid(serializers.ReasonSerializer, request)
        payment = services.reverse_payment(payment=self.get_object(), request=request, **data)
        return Response(self.get_serializer(payment).data)


class ExpenseViewSet(
    FinancePermission,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.ExpenseSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Expense.objects.none()
        return _filtered(self.request, Expense.objects.all(), "project")

    @transaction.atomic
    def perform_create(self, serializer):
        if serializer.validated_data["spent_on"] > services.today():
            raise ValidationError({"spent_on": ["This date is in the future."]})
        expense = serializer.save(recorded_by=self.request.user)
        record(
            "expense.recorded",
            request=self.request,
            obj=expense,
            after={"amount": str(expense.amount)},
        )

    @extend_schema(request=serializers.ReasonSerializer, responses=serializers.ExpenseSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        data = _valid(serializers.ReasonSerializer, request)
        with transaction.atomic():
            expense = Expense.objects.select_for_update().get(pk=self.get_object().pk)
            if not expense.is_void:
                expense.is_void = True
                expense.save(update_fields=["is_void", "updated_at"])
                record("expense.voided", request=request, obj=expense, after=data)
        return Response(self.get_serializer(expense).data)


class SummaryView(APIView):
    """Totals and margin per currency. Filter one project with ?project=<id>."""

    permission_classes = [HasCode]
    required_codes = {"GET": "finance.view"}

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        invoices = _filtered(request, Invoice.objects.all(), "project")
        expenses = _filtered(request, Expense.objects.all(), "project")
        return Response({"currencies": services.summary(invoices, expenses)})
