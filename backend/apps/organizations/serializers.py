from rest_framework import serializers
from .models import Organization

LOGO_TYPES = {"png", "jpg", "jpeg", "webp"}
LOGO_MAX_MB = 2

class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_logo(self, f):
        if not f:
            return f
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        if ext not in LOGO_TYPES:
            raise serializers.ValidationError("The logo must be a PNG, JPG or WebP image.")
        if f.size > LOGO_MAX_MB * 1024 * 1024:
            raise serializers.ValidationError(f"The logo must be {LOGO_MAX_MB} MB or smaller.")
        return f


class BrandingSerializer(serializers.Serializer):
    name = serializers.CharField(allow_null=True)
    logo_url = serializers.CharField(allow_null=True)