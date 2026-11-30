"""The project board: default stages from planning, stage management by the branch's PM, moving cards."""
import datetime
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.hr.models import Employee
from apps.organizations.models import Organization
from . import services
from .models import ProjectStage, Task, TaskStageHistory

TODAY = datetime.date.today()


def body(res, code=200):
    assert res.status_code == code, (res.status_code, getattr(res, "data", None))
    d = res.data
    return d["data"] if isinstance(d, dict) and "success" in d else d


class StageBase(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.pm_user = make_user("pm", "project_manager", [self.a])
        self.pm = api_client(self.pm_user)
        self.pm_b = api_client(make_user("pm_b", "project_manager", [self.b]))
        self.dev_user = make_user("dev", "project_employee", [self.a])
        self.dev = api_client(self.dev_user)
        self.emp = Employee.objects.get(user=self.dev_user)
        client = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        p = services.create_handover_project("Portal", client, self.a, 1000, "", self.pm_user)
        self.project = services.plan_project(p, self.pm_user, TODAY, TODAY + datetime.timedelta(days=60))
        services.change_project_status(self.project, "active", self.pm_user)
        services.add_member(self.project, self.emp, "Dev")
        self.stages = {s.name: s for s in self.project.stages.all()}
        self.task = self.new_task("Build", self.emp)

    def new_task(self, title, emp=None, **over):
        data = {"project": str(self.project.id), "title": title, "start_date": TODAY.isoformat(),
                "due_date": (TODAY + datetime.timedelta(days=5)).isoformat(), "estimated_hours": "8",
                "assigned_employee": str(emp.id) if emp else None, **over}
        return Task.objects.get(pk=body(self.pm.post("/api/v1/tasks/", data, format="json"), 201)["id"])

    def move(self, client, task, stage, **extra):
        return client.post(f"/api/v1/tasks/{task.id}/move/", {"stage": str(stage.id), **extra}, format="json")


class StageManagementTests(StageBase):
    def test_planning_creates_the_default_stages_and_new_tasks_start_in_to_do(self):
        self.assertEqual([(s.name, s.status, s.sequence) for s in self.project.stages.all()],
                         [("To do", "todo", 0), ("In progress", "in_progress", 1), ("Review", "review", 2), ("Done", "completed", 3)])
        self.assertEqual((self.task.stage.name, self.task.status), ("To do", "todo"))
        t = self.new_task("Straight to review", stage=str(self.stages["Review"].id))
        self.assertEqual((t.stage.name, t.status), ("Review", "review"))

    def test_add_rename_reorder_and_delete(self):
        testing = body(self.pm.post("/api/v1/project-stages/", {"project": str(self.project.id), "name": " Testing "}, format="json"), 201)
        self.assertEqual((testing["name"], testing["sequence"], testing["status"]), ("Testing", 4, ""))
        res = self.pm.post("/api/v1/project-stages/", {"project": str(self.project.id), "name": "testing"}, format="json")
        self.assertIn("already has a stage", res.data["errors"]["name"][0])
        self.assertEqual(body(self.pm.patch(f"/api/v1/project-stages/{testing['id']}/", {"name": "QA"}, format="json"))["name"], "QA")
        done = self.stages["Done"]
        self.assertEqual(body(self.pm.patch(f"/api/v1/project-stages/{done.id}/", {"name": "Delivered"}, format="json"))["name"], "Delivered")
        order = [testing["id"]] + [str(s.id) for s in self.project.stages.exclude(pk=testing["id"])]
        names = [s["name"] for s in body(self.pm.post("/api/v1/project-stages/reorder/", {"project": str(self.project.id), "order": order}, format="json"))]
        self.assertEqual(names, ["QA", "To do", "In progress", "Review", "Delivered"])
        res = self.pm.post("/api/v1/project-stages/reorder/", {"project": str(self.project.id), "order": order[:2]}, format="json")
        self.assertIn("order", res.data["errors"])
        self.assertTrue(AuditLog.objects.filter(record_type="projectstage", action="create").exists())

    def test_a_stage_with_tasks_or_a_default_stage_cannot_be_deleted(self):
        qa = body(self.pm.post("/api/v1/project-stages/", {"project": str(self.project.id), "name": "QA"}, format="json"), 201)
        qa_stage = ProjectStage.objects.get(pk=qa["id"])
        body(self.move(self.pm, self.task, qa_stage))
        res = self.pm.delete(f"/api/v1/project-stages/{qa['id']}/")
        self.assertEqual(res.data["errors"]["stage"], ['"QA" still has 1 task(s). Move them to another stage first.'])
        res = self.pm.delete(f"/api/v1/project-stages/{self.stages['Review'].id}/")
        self.assertIn("stands for the task status", res.data["errors"]["stage"][0])
        body(self.move(self.pm, self.task, self.stages["To do"]))
        self.assertEqual(self.pm.delete(f"/api/v1/project-stages/{qa['id']}/").status_code, 200)
        self.assertTrue(AuditLog.objects.filter(record_type="projectstage", action="delete").exists())

    def test_only_the_branch_pm_manages_stages(self):
        data = {"project": str(self.project.id), "name": "X"}
        for role in ("project_employee", "employee", "sales_manager", "finance", "hr"):
            c = self.dev if role == "project_employee" else api_client(make_user(f"u_{role}", role, [self.a]))
            with self.subTest(role=role):
                self.assertEqual(c.post("/api/v1/project-stages/", data, format="json").status_code, 403)
                self.assertIn(c.patch(f"/api/v1/project-stages/{self.stages['Done'].id}/", {"name": "Y"}, format="json").status_code, (403, 404))
        self.assertIn("project", self.pm_b.post("/api/v1/project-stages/", data, format="json").data["errors"])
        self.assertEqual(self.pm_b.patch(f"/api/v1/project-stages/{self.stages['Done'].id}/", {"name": "Y"}, format="json").status_code, 404)
        self.assertEqual(self.pm_b.get(f"/api/v1/projects/{self.project.id}/board/").status_code, 404)

    def test_no_stages_on_a_project_still_to_plan(self):
        p = services.create_handover_project("Later", self.project.client, self.a, 1, "", self.pm_user)
        self.assertEqual(p.stages.count(), 0)
        res = self.pm.post("/api/v1/project-stages/", {"project": str(p.id), "name": "X"}, format="json")
        self.assertIn("Set the planned start and end dates", res.data["errors"]["project"][0])


class MovingCardsTests(StageBase):
    def test_pm_moves_any_card_status_follows_default_stages_history_and_audit(self):
        body(self.move(self.pm, self.task, self.stages["Review"]))                    # any step for the PM
        self.task.refresh_from_db()
        self.assertEqual((self.task.stage.name, self.task.status), ("Review", "review"))
        h = TaskStageHistory.objects.get(task=self.task)
        self.assertEqual((h.from_stage, h.to_stage, h.from_status, h.to_status, h.changed_by), ("To do", "Review", "todo", "review", self.pm_user))
        self.assertTrue(AuditLog.objects.filter(record_type="task", action="status_change", record_id=str(self.task.id)).exists())
        self.assertEqual([x["to_stage"] for x in body(self.pm.get(f"/api/v1/tasks/{self.task.id}/history/"))], ["Review"])

    def test_custom_stages_keep_the_status(self):
        qa = services.add_stage(self.project, self.pm_user, "QA")
        body(self.move(self.pm, self.task, self.stages["In progress"]))
        body(self.move(self.pm, self.task, qa))
        self.task.refresh_from_db()
        self.assertEqual((self.task.stage.name, self.task.status), ("QA", "in_progress"))
        body(self.pm.post(f"/api/v1/tasks/{self.task.id}/status/", {"status": "review"}, format="json"))   # status buttons
        self.task.refresh_from_db()
        self.assertEqual((self.task.stage.name, self.task.status), ("QA", "review"))                   # stays in QA
        body(self.pm.post(f"/api/v1/tasks/{self.task.id}/status/", {"status": "completed"}, format="json"))
        self.task.refresh_from_db()
        self.assertEqual((self.task.stage.name, self.task.status), ("Done", "completed"))              # Done wins

    def test_status_buttons_move_the_card(self):
        body(self.dev.post(f"/api/v1/tasks/{self.task.id}/status/", {"status": "in_progress"}, format="json"))
        self.task.refresh_from_db()
        self.assertEqual(self.task.stage.name, "In progress")

    def test_the_assignee_moves_only_own_cards_along_the_usual_steps(self):
        self.assertEqual(self.move(self.dev, self.task, self.stages["Review"]).status_code, 400)       # two steps at once
        body(self.move(self.dev, self.task, self.stages["In progress"]))
        body(self.move(self.dev, self.task, self.stages["Review"]))
        self.assertEqual(self.move(self.dev, self.task, self.stages["Done"]).status_code, 403)          # PM completes
        qa = services.add_stage(self.project, self.pm_user, "QA")
        res = self.move(self.dev, self.task, qa)
        self.assertEqual((res.status_code, res.data["message"]), (403, "Only a project manager can move a task to this stage."))
        other = self.new_task("Someone else's")
        self.assertEqual(self.move(self.dev, other, self.stages["In progress"]).status_code, 404)        # not visible

    def test_wrong_stage_and_closed_project(self):
        other_project = services.create_handover_project("Other", self.project.client, self.a, 1, "", self.pm_user)
        other_project = services.plan_project(other_project, self.pm_user, TODAY, TODAY)
        res = self.move(self.pm, self.task, other_project.stages.first())
        self.assertEqual(res.data["errors"]["stage"], ["Pick a stage of this project."])
        self.assertIn("stage", self.pm.post(f"/api/v1/tasks/{self.task.id}/move/", {"stage": "nope"}, format="json").data["errors"])
        services.change_project_status(self.project, "on_hold", self.pm_user)
        self.assertEqual(self.move(self.pm, self.task, self.stages["Review"]).status_code, 400)

    def test_board_columns_counts_and_what_an_employee_sees(self):
        self.new_task("Unassigned")
        board = body(self.pm.get(f"/api/v1/projects/{self.project.id}/board/"))
        self.assertEqual([(c["name"], c["task_count"]) for c in board["stages"]],
                         [("To do", 2), ("In progress", 0), ("Review", 0), ("Done", 0)])
        self.assertTrue(board["can_manage"])
        mine = body(self.dev.get(f"/api/v1/projects/{self.project.id}/board/"))
        self.assertEqual([c["title"] for c in mine["stages"][0]["cards"]], ["Build"])
        self.assertFalse(mine["can_manage"])


class DefaultStagesMigrationTests(TransactionTestCase):
    """0005: existing projects with dates get the default stages and their tasks are placed by status."""
    BEFORE, AFTER = [("projects", "0004_project_to_plan")], [("projects", "0005_project_stages")]

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def test_existing_projects_get_their_board(self):
        old = self.migrate(self.BEFORE)
        get = old.get_model
        org = get("organizations", "Organization").objects.create(name="Acme", company_code="ACME")
        branch = get("branches", "Branch").objects.create(organization=org, name="A", branch_code="A")
        client = get("crm", "Client").objects.create(name="C", email="c@x.com", branch=branch)
        Project, Task = get("projects", "Project"), get("projects", "Task")
        planned = Project.objects.create(project_code="P-1", name="Old", client=client, branch=branch, status="active",
                                         start_date=TODAY, end_date=TODAY)
        waiting = Project.objects.create(project_code="P-2", name="To plan", client=client, branch=branch, status="to_plan")
        for status in ("todo", "in_progress", "review", "completed", "review"):
            Task.objects.create(project=planned, title=status, due_date=TODAY, status=status)
        new = self.migrate(self.AFTER)
        Stage, NewTask = new.get_model("projects", "ProjectStage"), new.get_model("projects", "Task")
        self.assertEqual(list(Stage.objects.filter(project_id=planned.pk).order_by("sequence").values_list("name", "status")),
                         [("To do", "todo"), ("In progress", "in_progress"), ("Review", "review"), ("Done", "completed")])
        self.assertFalse(Stage.objects.filter(project_id=waiting.pk).exists())
        for t in NewTask.objects.filter(project_id=planned.pk).select_related("stage"):
            self.assertEqual(t.stage.status, t.status)
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
