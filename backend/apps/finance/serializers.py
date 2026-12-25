from decimal import Decimal

from rest_framework import serializers

from .models import Expense, Invoice, InvoiceLine, Payment

AMOUNT = {"max_digits": 12, "decimal_places": 2}
CENT = Decimal("0.01")


class InvoiceLineSerializer(serializers.ModelSerializer):
    quantity = serializers.DecimalField(
        max_digits=8, decimal_places=2, min_value=CENT, required=False
    )
    unit_price = serializers.DecimalField(max_digits=11, decimal_places=2, min_value=Decimal(0))
    tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal(0), max_value=100, required=False
    )

    class Meta:
        model = InvoiceLine
        fields = ("description", "quantity", "unit_price", "tax_rate", "line_total")
        read_only_fields = ("line_total",)


class InvoiceSerializer(serializers.ModelSerializer):
    lines = InvoiceLineSerializer(many=True, required=False, max_length=50)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)

    class Meta:
        model = Invoice
        exclude = ("bill_to",)
        read_only_fields = (
            "number",
            "status",
            "issue_date",
            "subtotal",
            "tax_total",
            "total",
            "amount_paid",
            "void_reason",
            "created_by",
        )

    def validate_currency(self, value):
        return value.upper()


class InvoicePaymentSerializer(serializers.ModelSerializer):
    amount = serializers.DecimalField(**AMOUNT, min_value=CENT)
    idempotency_key = serializers.CharField(max_length=80)

    class Meta:
        model = Payment
        exclude = ("invoice",)
        read_only_fields = ("is_reversed", "reversal_reason", "recorded_by")


class ExpenseSerializer(serializers.ModelSerializer):
    amount = serializers.DecimalField(**AMOUNT, min_value=CENT)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)

    class Meta:
        model = Expense
        fields = "__all__"
        read_only_fields = ("recorded_by", "is_void")

    def validate_currency(self, value):
        return value.upper()


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)
