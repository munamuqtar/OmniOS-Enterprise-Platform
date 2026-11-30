import django_filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated, BasePermission, SAFE_METHODS
from apps.core.filters import ListTotalsMixin
from apps.core.mixins import BranchScopedMixin
from apps.core.permissions import HasRole
from apps.core.responses import ok
from .models import Client, Lead
from apps.notifications import events
from .serializers import (ClientSerializer, LeadSerializer, QualifySerializer, UnqualifySerializer,
                          StatusSerializer, ConvertSerializer, ActivitySerializer, HistorySerializer)
from . import services
from django.db.models import Count, F, Prefetch, Q, Sum
from . import access
from .models import Activity, Opportunity
from .serializers import ActivitySerializer, OpportunitySerializer, OppStageSerializer, OppHistorySerializer

SALES = [IsAuthenticated, HasRole.of("sales")]   # Super Admin always passes

class LeadViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Lead.objects.select_related("owner", "branch", "converted_client").order_by("-created_at")
    serializer_class = LeadSerializer
    permission_classes = SALES
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["name", "company_name", "email", "phone"]
    filterset_fields = ["status", "branch", "owner", "source"]

    def perform_create(self, serializer):
        user = self.request.user
        lead = serializer.save(created_by=user, owner=serializer.validated_data.get("owner") or user)
        events.lead_assigned(lead, user)          # <-- new line

    def perform_update(self, serializer):         # <-- new method
        old_owner = serializer.instance.owner_id
        lead = serializer.save()
        if lead.owner_id and lead.owner_id != old_owner:
            events.lead_assigned(lead, self.request.user)

    @action(detail=True, methods=["post"])
    def qualify(self, request, pk=None):
        s = QualifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        lead = services.qualify(self.get_object(), request.user, s.validated_data)
        return ok(LeadSerializer(lead, context={"request": request}).data, "Lead qualified")

    @action(detail=True, methods=["post"])
    def unqualify(self, request, pk=None):
        s = UnqualifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        lead = services.mark_unqualified(self.get_object(), request.user, s.validated_data["reason"])
        return ok(LeadSerializer(lead, context={"request": request}).data, "Lead marked unqualified")

    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, pk=None):
        s = StatusSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        lead = services.change_status(self.get_object(), s.validated_data["status"],
                                      request.user, s.validated_data["reason"])
        return ok(LeadSerializer(lead, context={"request": request}).data, "Status updated")

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        s = ConvertSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        lead, client = services.convert_to_client(self.get_object(), request.user, **s.validated_data)
        return ok({"lead": LeadSerializer(lead, context={"request": request}).data,
                   "client": ClientSerializer(client, context={"request": request}).data},
                  "Lead converted to client", status=201)

    @action(detail=True, methods=["get", "post"])
    def activities(self, request, pk=None):
        lead = self.get_object()
        if request.method == "POST":
            s = ActivitySerializer(data=request.data)
            s.is_valid(raise_exception=True)
            s.save(lead=lead, created_by=request.user)
            return ok(s.data, "Activity added", status=201)
        return ok(ActivitySerializer(lead.activities.select_related("created_by"), many=True).data)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        return ok(HistorySerializer(self.get_object().history.all(), many=True).data)

class ClientPermission(BasePermission):
    """Sales and Super Admin write. Finance and Project Manager can read (needed for invoices/projects)."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if u.is_super_admin or "sales" in u.access:
            return True
        return request.method in SAFE_METHODS and bool(u.role_codes & {"finance", "project_manager"})

class ClientViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Client.objects.select_related("branch").order_by("-created_at")
    serializer_class = ClientSerializer
    permission_classes = [ClientPermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["name", "company_name", "email", "phone"]
    filterset_fields = ["status", "branch"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """Client history. Quotes/projects/invoices are added to this in later phases."""
        client = self.get_object()
        lead = getattr(client, "source_lead", None)
        opps = client.opportunities.order_by("-created_at")
        return ok({"client": ClientSerializer(client, context={"request": request}).data,
                   "opportunities": [{"id": o.id, "name": o.name, "stage": o.stage,
                                      "expected_revenue": o.expected_revenue, "created_at": o.created_at} for o in opps],
                   "source_lead": str(lead.id) if lead else None,
                   "lead_history": HistorySerializer(lead.history.all(), many=True).data if lead else []})



PLANNED_FIRST = Activity.objects.filter(status="planned").order_by(F("due_at").asc(nulls_last=True), "created_at")
BOARD_LIMIT = 200
BOARD_SORTS = {"newest": ("-created_at",), "stars": ("-priority", "-created_at"),
               "revenue": ("-expected_revenue", "-created_at")}      # cards per column; the column totals always count every card


class OpportunityFilter(django_filters.FilterSet):
    """activity_due=today|overdue: opportunities with such a planned activity; with activity_mine=true, one
    assigned to me (the dashboard cards "My activities due today / overdue" link here)."""
    activity_due = django_filters.ChoiceFilter(choices=[(k, k.title()) for k in services.DUE_KINDS],
                                               method="filter_activity_due", label="Has a planned activity due")
    activity_mine = django_filters.BooleanFilter(method="filter_activity_mine", label="The activity is assigned to me")

    class Meta:
        model = Opportunity
        fields = {"stage": ["exact", "in"], "branch": ["exact"], "owner": ["exact"], "client": ["exact"],
                  "priority": ["exact"]}

    def _activities(self):
        kind = self.form.cleaned_data.get("activity_due")
        acts = services.due_activities(kind) if kind else Activity.objects.filter(status="planned")
        if self.form.cleaned_data.get("activity_mine"):
            acts = acts.filter(assigned_to=self.request.user)
        return acts

    def filter_activity_due(self, qs, name, value):
        return qs.filter(pk__in=self._activities().values("opportunity")) if value else qs

    def filter_activity_mine(self, qs, name, value):
        if not value or self.form.cleaned_data.get("activity_due"):     # applied once, by filter_activity_due
            return qs
        return qs.filter(pk__in=self._activities().values("opportunity"))


class OpportunityViewSet(ListTotalsMixin, BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Opportunity.objects.select_related("lead", "client", "owner", "branch") \
                                  .annotate(n_quotes=Count("quotes", distinct=True)) \
                                  .prefetch_related(Prefetch("activities", to_attr="planned_activities",
                                                             queryset=PLANNED_FIRST)).order_by("-created_at")
    serializer_class = OpportunitySerializer
    permission_classes = SALES
    http_method_names = ["get", "post", "put", "patch", "head", "options"]     # PATCH: the star rating
    search_fields = ["name", "contact_name", "contact_email", "client__name", "lead__name"]
    filterset_class = OpportunityFilter
    totals_fields = (("expected_revenue", None),)

    def get_queryset(self):
        qs = super().get_queryset()                       # branch isolation first
        u = self.request.user
        return qs if access.sees_whole_branch(u) else qs.filter(access.own_opportunities(u))

    def perform_create(self, serializer):
        u = self.request.user
        serializer.save(created_by=u, owner=serializer.validated_data.get("owner") or u)

    @action(detail=True, methods=["post"])
    def stage(self, request, pk=None):
        """The kanban transition: validated, recorded in the history and the audit log."""
        s = OppStageSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        opp = services.change_opp_stage(self.get_object(), s.validated_data["stage"],
                                        request.user, s.validated_data["reason"])
        opp = self.get_queryset().get(pk=opp.pk)
        return ok(OpportunitySerializer(opp, context={"request": request}).data, "Stage updated")

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        rows = self.get_object().history.select_related("changed_by").order_by("created_at")
        return ok(OppHistorySerializer(rows, many=True).data)

    @action(detail=False, methods=["get"])
    def board(self, request):
        """Kanban data: one column per open stage with its card count and expected revenue."""
        qs = self.filter_queryset(self.get_queryset())
        raw_min = request.query_params.get("min_priority")
        if raw_min not in (None, ""):
            if raw_min not in {str(n) for n in range(6)}:
                raise ValidationError({"min_priority": ["Use a number of stars from 0 to 5."]})
            qs = qs.filter(priority__gte=int(raw_min))
        sort = request.query_params.get("sort") or "newest"
        if sort not in BOARD_SORTS:
            raise ValidationError({"sort": [f"Sort by one of: {', '.join(BOARD_SORTS)}."]})
        qs = qs.order_by(*BOARD_SORTS[sort])
        totals = {r["stage"]: r for r in qs.order_by().values("stage").annotate(n=Count("id"), t=Sum("expected_revenue"))}
        columns = []
        for stage in services.OPEN_STAGES:
            cards = qs.filter(stage=stage)[:BOARD_LIMIT]
            columns.append({"stage": stage, "label": services.STAGE_LABEL[stage],
                            "count": totals.get(stage, {}).get("n", 0),
                            "expected_revenue": totals.get(stage, {}).get("t") or 0,
                            "cards": OpportunitySerializer(cards, many=True, context={"request": request}).data})
        return ok({"columns": columns, "lost_count": totals.get("lost", {}).get("n", 0)})

    @action(detail=False, methods=["get"])
    def pipeline(self, request):
        """Sales pipeline: count and expected revenue per stage (branch-scoped)."""
        qs = self.filter_queryset(self.get_queryset()).order_by()
        rows = {r["stage"]: r for r in qs.values("stage").annotate(n=Count("id"), total=Sum("expected_revenue"))}
        return ok([{"stage": s, "count": rows.get(s, {}).get("n", 0),
                    "value": rows.get(s, {}).get("total") or 0} for s, _ in Opportunity.Stage.choices])



class ActivityFilter(django_filters.FilterSet):
    mine = django_filters.BooleanFilter(method="filter_mine")
    branch = django_filters.UUIDFilter(field_name="opportunity__branch_id")
    due_on = django_filters.DateFilter(field_name="due_at", lookup_expr="date", label="Due on this (local) date")
    due_before = django_filters.IsoDateTimeFilter(field_name="due_at", lookup_expr="lt")

    class Meta:
        model = Activity
        fields = ["opportunity", "status", "type", "assigned_to"]

    def filter_mine(self, qs, name, value):
        return qs.filter(assigned_to=self.request.user) if value else qs


class ActivityViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    """Opportunity activities. Same access as the opportunity itself: Sales of the branch and Super Admin."""
    branch_field = "opportunity__branch_id"
    queryset = Activity.objects.select_related("opportunity", "assigned_to", "created_by")
    serializer_class = ActivitySerializer
    permission_classes = SALES
    http_method_names = ["get", "post", "delete", "head", "options"]
    filterset_class = ActivityFilter
    search_fields = ["summary", "opportunity__name"]

    def get_queryset(self):
        qs = super().get_queryset()
        u = self.request.user
        return qs if access.sees_whole_branch(u) else qs.filter(Q(opportunity__owner=u) | Q(assigned_to=u))

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        u = request.user
        if not access.sees_whole_branch(u) and d["opportunity"].owner_id != u.id:
            raise ValidationError({"opportunity": ["You can only plan activities on your own opportunities."]})
        act = services.schedule_activity(d["opportunity"], request.user, d.get("type", "todo"), d["summary"],
                                         d.get("due_at"), d.get("assigned_to"))
        return ok(self.get_serializer(act).data, "Activity scheduled", status=201)

    def destroy(self, request, *args, **kwargs):
        services.delete_activity(self.get_object(), request.user)
        return ok(message="Activity deleted")

    @action(detail=True, methods=["post"])
    def done(self, request, pk=None):
        return ok(self.get_serializer(services.complete_activity(self.get_object(), request.user)).data,
                  "Activity done")
