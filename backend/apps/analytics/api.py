from datetime import timedelta

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import HasCode
from apps.proposals.services import today

from .reports import REPORTS, SALES, Params


class ParamsSerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    days = serializers.IntegerField(required=False, default=14, min_value=1, max_value=365)

    def validate(self, data):
        data.setdefault("end", today())
        data.setdefault("start", data["end"] - timedelta(days=364))
        if data["start"] > data["end"]:
            raise serializers.ValidationError({"start": ["This is after the end date."]})
        return data


class ReportListView(APIView):
    """The reports the signed-in user may open."""

    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="analytics_list", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        codes = request.user.permission_codes()
        return Response({"reports": [name for name, (_, code) in REPORTS.items() if code in codes]})


class ReportView(APIView):
    """One company-wide report. Finance reports need analytics.view_finance."""

    permission_classes = [HasCode]

    @property
    def required_codes(self):
        report = REPORTS.get(self.kwargs.get("name"))
        return {"GET": report[1] if report else SALES}

    @extend_schema(
        parameters=[
            OpenApiParameter("start", OpenApiTypes.DATE),
            OpenApiParameter("end", OpenApiTypes.DATE),
            OpenApiParameter("days", OpenApiTypes.INT, description="For stalled-deals."),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, name):
        if name not in REPORTS:
            raise NotFound("There is no report with this name.")
        serializer = ParamsSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        params = Params(**serializer.validated_data)
        return Response(
            {
                "report": name,
                "start": params.start,
                "end": params.end,
                **REPORTS[name][0](params),
            }
        )
