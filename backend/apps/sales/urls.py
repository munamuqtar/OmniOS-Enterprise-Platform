from rest_framework.routers import DefaultRouter
from .views import QuoteViewSet, SalesOrderViewSet, TaxViewSet

router = DefaultRouter()
router.register("quotes", QuoteViewSet, basename="quote")
router.register("taxes", TaxViewSet, basename="tax")
router.register("sales-orders", SalesOrderViewSet, basename="sales-order")
urlpatterns = router.urls