from rest_framework.routers import DefaultRouter
from .views import (AttendanceViewSet, DepartmentViewSet, EmployeeViewSet, ExpenseViewSet, PayslipViewSet,
                    TimeOffViewSet)

router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("employees", EmployeeViewSet, basename="employee")
router.register("attendance", AttendanceViewSet, basename="attendance")
router.register("time-off", TimeOffViewSet, basename="time-off")
router.register("expenses", ExpenseViewSet, basename="expense")
router.register("payslips", PayslipViewSet, basename="payslip")
urlpatterns = router.urls
