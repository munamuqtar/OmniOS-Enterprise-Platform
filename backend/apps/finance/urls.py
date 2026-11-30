from rest_framework.routers import DefaultRouter
from .views import BankAccountViewSet, FinanceOrderViewSet, InvoiceViewSet, PaymentViewSet

router = DefaultRouter()
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("finance-orders", FinanceOrderViewSet, basename="finance-order")
router.register("payments", PaymentViewSet, basename="payment")
router.register("bank-accounts", BankAccountViewSet, basename="bank-account")
urlpatterns = router.urls