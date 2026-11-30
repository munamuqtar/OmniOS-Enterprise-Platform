import datetime
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

OLD = [("crm", "0002_opportunity_opportunitystagehistory_and_more")]
NEW = [("crm", "0003_opportunity_kanban_stages")]


class OpportunityStageMigrationTests(TransactionTestCase):
    """Existing opportunities keep their place in the pipeline and get contact details from the client."""

    def test_old_stages_are_mapped_to_the_kanban_stages(self):
        executor = MigrationExecutor(connection)
        executor.migrate(OLD)
        old_apps = executor.loader.project_state(OLD).apps
        Org = old_apps.get_model("organizations", "Organization")
        Branch = old_apps.get_model("branches", "Branch")
        Client = old_apps.get_model("crm", "Client")
        Opp = old_apps.get_model("crm", "Opportunity")
        branch = Branch.objects.create(organization=Org.objects.create(name="Acme", company_code="ACME"),
                                       name="A", branch_code="A")
        client = Client.objects.create(name="Sahan Foods", contact_person="Sahan", email="s@x.com",
                                       phone="+252 1", branch=branch)
        for stage in ("prospecting", "qualification", "proposal", "negotiation", "won", "lost"):
            Opp.objects.create(name=stage, client=client, branch=branch, value=100, stage=stage,
                               expected_close_date=datetime.date(2027, 1, 1))

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(NEW)
        new_apps = executor.loader.project_state(NEW).apps
        rows = {o.name: o for o in new_apps.get_model("crm", "Opportunity").objects.all()}
        self.assertEqual({k: v.stage for k, v in rows.items()}, {
            "prospecting": "new", "qualification": "qualified", "proposal": "proposition",
            "negotiation": "proposition", "won": "approved", "lost": "lost"})
        won = rows["won"]
        self.assertEqual((won.expected_revenue, won.contact_name, won.contact_email, won.probability),
                         (100, "Sahan", "s@x.com", 100))

        executor = MigrationExecutor(connection)            # leave the schema at the latest state
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())


class ActivityDueAtMigrationTests(TransactionTestCase):
    """Activities that only had a due date get a due date and time (09:00 local); the migration also reverses."""
    BEFORE = [("crm", "0005_opportunity_priority")]
    AFTER = [("crm", "0006_activity_due_at")]

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def test_dates_become_nine_o_clock_local_and_back(self):
        import zoneinfo
        from django.conf import settings
        old = self.migrate(self.BEFORE)
        Org, Branch = old.get_model("organizations", "Organization"), old.get_model("branches", "Branch")
        Opp, Act = old.get_model("crm", "Opportunity"), old.get_model("crm", "Activity")
        branch = Branch.objects.create(organization=Org.objects.create(name="Acme", company_code="ACME"),
                                       name="A", branch_code="A")
        opp = Opp.objects.create(name="O", contact_name="C", contact_email="c@x.com", contact_phone="+252 1",
                                 expected_revenue=10, branch=branch)
        Act.objects.create(opportunity=opp, summary="dated", due_date=datetime.date(2026, 12, 3))
        Act.objects.create(opportunity=opp, summary="undated", due_date=None)

        new = self.migrate(self.AFTER)
        rows = {a.summary: a for a in new.get_model("crm", "Activity").objects.all()}
        local = rows["dated"].due_at.astimezone(zoneinfo.ZoneInfo(settings.TIME_ZONE))
        self.assertEqual((local.date(), local.hour, local.minute), (datetime.date(2026, 12, 3), 9, 0))
        self.assertIsNone(rows["undated"].due_at)

        back = self.migrate(self.BEFORE)
        rows = {a.summary: a for a in back.get_model("crm", "Activity").objects.all()}
        self.assertEqual((rows["dated"].due_date, rows["undated"].due_date), (datetime.date(2026, 12, 3), None))
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())     # leave the schema at the latest state
