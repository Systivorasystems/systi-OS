import csv
import io

from django.db import transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.parsers import MultiPartParser

from apps.audit.services import record
from apps.common.permissions import HasCode
from apps.leads.models import LeadSource

from .models import SearchRun
from .tasks import run_import

COLUMNS = {
    "name",
    "website_url",
    "phone",
    "public_email",
    "industry",
    "city",
    "country",
    "address",
    "source_reference",
}
MAX_ROWS = 1000
MAX_BYTES = 1_000_000


class SearchRunSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)
    source = serializers.PrimaryKeyRelatedField(queryset=LeadSource.objects.filter(kind="csv"))

    class Meta:
        model = SearchRun
        exclude = ("rows",)
        read_only_fields = (
            "created_by",
            "status",
            "filename",
            "total",
            "created_count",
            "duplicate_count",
            "error_count",
            "report",
        )

    def validate_file(self, upload):
        if upload.size > MAX_BYTES:
            raise serializers.ValidationError("The file is larger than 1 MB.")
        try:
            text = upload.read().decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error) as error:
            raise serializers.ValidationError("Upload a valid UTF-8 CSV file.") from error
        headers = set(reader.fieldnames or [])
        if "name" not in headers or headers - COLUMNS:
            allowed = ", ".join(sorted(COLUMNS))
            raise serializers.ValidationError(f"'name' is required. Allowed columns: {allowed}.")
        if not rows or len(rows) > MAX_ROWS:
            raise serializers.ValidationError(f"Include between 1 and {MAX_ROWS} rows.")
        cleaned = [{k: (v or "").strip() for k, v in row.items() if k} for row in rows]
        return {"name": upload.name[:200], "rows": cleaned}

    def create(self, data):
        upload = data.pop("file")
        return SearchRun.objects.create(
            filename=upload["name"], rows=upload["rows"], total=len(upload["rows"]), **data
        )


class SearchRunViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = SearchRunSerializer
    parser_classes = [MultiPartParser]
    permission_classes = [HasCode]
    required_codes = {"GET": "leads.import", "POST": "leads.import"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SearchRun.objects.none()
        runs = SearchRun.objects.all()
        user = self.request.user
        return runs if user.has_code("leads.view_all") else runs.filter(created_by=user)

    @transaction.atomic
    def perform_create(self, serializer):
        run = serializer.save(created_by=self.request.user)
        record("prospecting.import_started", request=self.request, obj=run)
        transaction.on_commit(lambda: run_import.delay(str(run.pk)))
