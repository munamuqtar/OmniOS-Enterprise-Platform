from rest_framework.routers import DefaultRouter
from .views import ProjectStageViewSet, ProjectViewSet, TaskViewSet

router = DefaultRouter()
router.register("projects", ProjectViewSet, basename="project")
router.register("tasks", TaskViewSet, basename="task")
router.register("project-stages", ProjectStageViewSet, basename="project-stage")
urlpatterns = router.urls