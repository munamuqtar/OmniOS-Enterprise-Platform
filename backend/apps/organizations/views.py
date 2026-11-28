from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from apps.core.responses import ok
from apps.core.permissions import HasRole
from .models import Organization
from .serializers import BrandingSerializer, OrganizationSerializer

class OrganizationViewSet(viewsets.ModelViewSet):
    queryset = Organization.objects.all()
    serializer_class = OrganizationSerializer
    permission_classes = [IsAuthenticated, HasRole.of("super_admin")]
    http_method_names = ["get", "post", "put", "head", "options"]   # spec: GET, POST, PUT only
    search_fields = ["name", "company_code"]


class BrandingView(APIView):
    """Public: the company name and logo for the login page, sidebar and browser tab. Nothing else."""
    authentication_classes = []                # anonymous for everyone, so a stale token never breaks it
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    @extend_schema(responses=BrandingSerializer, auth=[], summary="Company name and logo (public)")
    def get(self, request):
        org = Organization.objects.order_by("created_at").only("name", "logo").first()
        return ok({"name": org.name if org else None,
                   "logo_url": org.logo.url if org and org.logo else None})
