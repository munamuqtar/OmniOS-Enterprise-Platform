import datetime
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import Lead, Client, LeadStatusHistory
from .models import Activity, Opportunity, OpportunityStageHistory

# which transitions are allowed by the manual status flow
TRANSITIONS = {
    "new": {"contacted", "pending", "qualified", "unqualified"},
    "contacted": {"pending", "qualified", "unqualified"},
    "pending": {"contacted", "qualified", "unqualified"},
    "qualified": {"unqualified"},
    "unqualified": {"contacted", "pending"},   # re-open
    "converted": set(),
}

def _record(lead, new_status, user, reason=""):
    LeadStatusHistory.objects.create(lead=lead, from_status=lead.status,
                                     to_status=new_status, changed_by=user, reason=reason)

@transaction.atomic
def change_status(lead, new_status, user, reason=""):
    lead = Lead.objects.select_for_update().get(pk=lead.pk)
    if new_status not in TRANSITIONS[lead.status]:
        raise ValidationError({"status": [f"Cannot change from '{lead.status}' to '{new_status}'."]})
    _record(lead, new_status, user, reason)
    lead.status = new_status
    lead.save(update_fields=["status", "updated_at"])
    return lead

@transaction.atomic
def qualify(lead, user, data):
    """data: business_requirement, budget, customer_interest, expected_timeline, notes"""
    lead = Lead.objects.select_for_update().get(pk=lead.pk)
    if lead.status == "converted":
        raise ValidationError({"status": ["Lead is already converted."]})
    for f in ("business_requirement", "budget", "customer_interest", "expected_timeline"):
        if data.get(f) in (None, ""):
            raise ValidationError({f: ["Required to qualify a lead."]})
        setattr(lead, f, data[f])
    if data.get("notes"):
        lead.notes = data["notes"]
    if "qualified" not in TRANSITIONS[lead.status] and lead.status != "qualified":
        raise ValidationError({"status": [f"Cannot qualify a lead that is '{lead.status}'."]})
    if lead.status != "qualified":
        _record(lead, "qualified", user)
    lead.status = "qualified"
    lead.unqualified_reason = ""
    lead.save()
    return lead

@transaction.atomic
def mark_unqualified(lead, user, reason):
    if not (reason or "").strip():
        raise ValidationError({"reason": ["A reason is required to mark a lead unqualified."]})
    lead = Lead.objects.select_for_update().get(pk=lead.pk)
    if "unqualified" not in TRANSITIONS[lead.status]:
        raise ValidationError({"status": [f"Cannot mark '{lead.status}' lead as unqualified."]})
    _record(lead, "unqualified", user, reason)
    lead.status = "unqualified"
    lead.unqualified_reason = reason
    lead.save()
    return lead

@transaction.atomic
def convert_to_client(lead, user, address="", contact_person=""):
    lead = Lead.objects.select_for_update().get(pk=lead.pk)
    if lead.status == "converted":
        raise ValidationError({"status": ["Lead is already converted."]})
    if lead.status != "qualified":
        raise ValidationError({"status": ["Only qualified leads can be converted."]})
    if not lead.email:
        raise ValidationError({"email": ["Lead needs an email to be converted."]})

    # duplicate check: same email or same name+company in the same branch
    dup = Client.objects.filter(branch=lead.branch).filter(
        Q(email__iexact=lead.email) |
        Q(name__iexact=lead.name, company_name__iexact=lead.company_name)).first()
    if dup:
        raise ValidationError({"client": [f"A client already exists: '{dup.name}' ({dup.email})."]})

    client = Client.objects.create(
        name=lead.name, company_name=lead.company_name, contact_person=contact_person or lead.name,
        email=lead.email, phone=lead.phone, address=address, branch=lead.branch, created_by=user)
    _record(lead, "converted", user, f"Converted to client {client.id}")
    lead.status = "converted"
    lead.converted_client = client
    lead.save()
    return lead, client

OPEN_STAGES = ["new", "qualified", "proposition", "approved"]
DEFAULT_PROB = {"new": 10, "qualified": 30, "proposition": 60, "approved": 100, "lost": 0}
STAGE_LABEL = dict(Opportunity.Stage.choices)


def customer_for_opportunity(opp, user):
    """The customer (Client) an approved opportunity belongs to. Reuses a matching customer of the
    same branch, and refuses to create a second customer with an email that already exists."""
    if opp.client_id:
        return opp.client
    if not (opp.contact_name or "").strip() or not opp.contact_email:
        raise ValidationError({"contact_email": ["Add the contact name and email before approving."]})
    same_email = Client.objects.filter(email__iexact=opp.contact_email)
    existing = same_email.filter(branch_id=opp.branch_id).first()
    if existing:
        return existing
    if same_email.exists():
        raise ValidationError({"contact_email": ["A customer with this email already exists in another branch."]})
    return Client.objects.create(
        name=opp.contact_name.strip(), company_name=opp.lead.company_name if opp.lead_id else "",
        contact_person=opp.contact_name.strip(), email=opp.contact_email, phone=opp.contact_phone,
        branch_id=opp.branch_id, created_by=user)


@transaction.atomic
def change_opp_stage(opp, new_stage, user, reason=""):
    """The kanban move. Validates it, records who/when/from/to, and creates the customer on Approved.
    The audit entry is written by the audit signal on the same save, inside this transaction."""
    opp = Opportunity.objects.select_for_update().get(pk=opp.pk)
    old = opp.stage
    if new_stage not in DEFAULT_PROB:
        raise ValidationError({"stage": [f"Unknown stage '{new_stage}'."]})
    if old == "lost":
        raise ValidationError({"stage": ["A lost opportunity cannot change stage."]})
    if new_stage == old:
        raise ValidationError({"stage": [f"The opportunity is already in {STAGE_LABEL[old]}."]})
    if old == "approved" and opp.quotes.exists():
        raise ValidationError({"stage": ["A quotation exists for this opportunity, so it must stay Approved."]})
    if new_stage == "lost":
        if not (reason or "").strip():
            raise ValidationError({"reason": ["A reason is required when marking an opportunity lost."]})
        opp.lost_reason = reason.strip()
    elif OPEN_STAGES.index(new_stage) - OPEN_STAGES.index(old) > 1:
        step = OPEN_STAGES[OPEN_STAGES.index(old) + 1]
        raise ValidationError({"stage": [f"Stages cannot be skipped. Move it to {STAGE_LABEL[step]} first."]})
    if new_stage == "approved":
        opp.client = customer_for_opportunity(opp, user)
        opp.approved_at = timezone.now()
    opp.stage = new_stage
    opp.probability = DEFAULT_PROB[new_stage]
    opp.save()
    OpportunityStageHistory.objects.create(opportunity=opp, from_stage=old, to_stage=new_stage,
                                           changed_by=user, reason=reason or "")
    return opp


# ---------------------------------------------------------------- opportunity activities

DUE_KINDS = ("today", "overdue")


def due_activities(kind, now=None):
    """Planned activities that are overdue (the due moment has passed) or due later today (local time).
    The two never overlap. The dashboard cards and the opportunity filters both use this."""
    now = now or timezone.now()
    planned = Activity.objects.filter(status="planned")
    if kind == "overdue":
        return planned.filter(due_at__lt=now)
    local = timezone.localtime(now)
    tomorrow = (local + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return planned.filter(due_at__gte=now, due_at__lt=tomorrow)


def _check_assignee(user, branch_id):
    if "sales" not in user.access or not user.is_active:
        raise ValidationError({"assigned_to": ["Assign the activity to an active Sales user."]})
    if branch_id not in user.branch_ids():
        raise ValidationError({"assigned_to": ["This Sales user has no access to the opportunity's branch."]})


@transaction.atomic
def schedule_activity(opp, user, type, summary, due_at=None, assigned_to=None):
    opp = Opportunity.objects.select_for_update().get(pk=opp.pk)
    if opp.stage == "lost":
        raise ValidationError({"opportunity": ["Activities cannot be scheduled on a lost opportunity."]})
    errors = {}
    if not (summary or "").strip():
        errors["summary"] = ["Describe the activity."]
    if due_at is not None and due_at < timezone.now():
        errors["due_at"] = ["The due date and time cannot be in the past."]
    if errors:
        raise ValidationError(errors)
    if assigned_to is None:
        assigned_to = user if "sales" in user.access else None
    if assigned_to is not None:
        _check_assignee(assigned_to, opp.branch_id)
    return Activity.objects.create(opportunity=opp, type=type, summary=summary.strip(), due_at=due_at,
                                   assigned_to=assigned_to, created_by=user)


@transaction.atomic
def complete_activity(activity, user):
    act = Activity.objects.select_for_update().get(pk=activity.pk)
    if act.status != "planned":
        raise ValidationError({"status": ["This activity is already done."]})
    act.status, act.done_at = "done", timezone.now()
    act.save()
    return act


@transaction.atomic
def delete_activity(activity, user):
    act = Activity.objects.select_for_update().get(pk=activity.pk)
    if act.status != "planned":
        raise ValidationError({"status": ["Only planned activities can be deleted. Done activities are kept as history."]})
    act.delete()
