from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import BrandingView, OrganizationViewSet

router = DefaultRouter()
router.register("organizations", OrganizationViewSet, basename="organization")
urlpatterns = [path("branding/", BrandingView.as_view()), *router.urls]