from rest_framework import serializers

from .models import Kind, Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "kind", "title", "body", "read_at", "created_at")
        read_only_fields = fields


class PreferenceSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Kind.choices)
    in_app = serializers.BooleanField(required=False)
    email = serializers.BooleanField(required=False)


class CountSerializer(serializers.Serializer):
    count = serializers.IntegerField()
