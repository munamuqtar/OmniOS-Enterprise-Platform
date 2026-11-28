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
