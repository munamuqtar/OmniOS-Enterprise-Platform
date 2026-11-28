from django.db import migrations, models

# Old pipeline stage -> new kanban stage.
STAGE_MAP = {"prospecting": "new", "qualification": "qualified", "proposal": "proposition",
             "negotiation": "proposition", "won": "approved", "lost": "lost"}
PROBABILITY = {"new": 10, "qualified": 30, "proposition": 60, "approved": 100, "lost": 0}


def forwards(apps, schema_editor):
    Opportunity = apps.get_model("crm", "Opportunity")
    History = apps.get_model("crm", "OpportunityStageHistory")
    for opp in Opportunity.objects.select_related("client", "lead"):
        opp.stage = STAGE_MAP.get(opp.stage, opp.stage)
        opp.probability = PROBABILITY.get(opp.stage, opp.probability)
        party = opp.client or opp.lead
        if party is not None and not opp.contact_email:
            opp.contact_name = getattr(party, "contact_person", "") or party.name
            opp.contact_email = party.email
            opp.contact_phone = party.phone
        opp.save()
    for h in History.objects.all():
        h.from_stage = STAGE_MAP.get(h.from_stage, h.from_stage)
        h.to_stage = STAGE_MAP.get(h.to_stage, h.to_stage)
        h.save(update_fields=["from_stage", "to_stage"])


def backwards(apps, schema_editor):
    reverse = {"new": "prospecting", "qualified": "qualification", "proposition": "proposal",
               "approved": "won", "lost": "lost"}
    Opportunity = apps.get_model("crm", "Opportunity")
    for opp in Opportunity.objects.all():
        opp.stage = reverse.get(opp.stage, opp.stage)
        opp.save(update_fields=["stage"])


class Migration(migrations.Migration):
    dependencies = [("crm", "0002_opportunity_opportunitystagehistory_and_more")]

    operations = [
        migrations.RenameField("opportunity", "value", "expected_revenue"),
        migrations.AddField("opportunity", "contact_name", models.CharField(blank=True, max_length=200)),
        migrations.AddField("opportunity", "contact_email", models.EmailField(blank=True, max_length=254)),
        migrations.AddField("opportunity", "contact_phone", models.CharField(blank=True, max_length=30)),
        migrations.AddField("opportunity", "approved_at", models.DateTimeField(blank=True, null=True)),
        migrations.AlterField("opportunity", "expected_close_date", models.DateField(blank=True, null=True)),
        migrations.AlterField("opportunity", "stage", models.CharField(
            choices=[("new", "New"), ("qualified", "Qualified"), ("proposition", "Proposition"),
                     ("approved", "Approved"), ("lost", "Lost")], default="new", max_length=14)),
        migrations.RunPython(forwards, backwards),
    ]
