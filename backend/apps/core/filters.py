"""Shared list filters and list totals, used by the dashboard drill-down links (see apps.reports.drilldown)."""
from decimal import Decimal
import django_filters
from django.db.models import Sum

ZERO = Decimal("0")


def sum_by_currency(qs, amount_field, currency_field="currency"):
    """[{currency, amount}] ordered by currency. The dashboards and the list totals both use this."""
    rows = qs.order_by().values(currency_field).annotate(t=Sum(amount_field)).order_by(currency_field)
    return [{"currency": r[currency_field], "amount": r["t"] or ZERO} for r in rows]


def total_of(qs, field, currency_field=None):
    return sum_by_currency(qs, field, currency_field) if currency_field else \
        qs.order_by().aggregate(t=Sum(field))["t"] or ZERO


class ListTotalsMixin:
    # Adds "totals" to a paginated list: the sums of `totals_fields` over every row that matches the filters,
    # not only the current page. totals_fields = (("balance", "currency"), ("hours", None), ...).
    # (A comment, not a docstring: drf-spectacular would show a mixin's docstring as the endpoint description.)
    totals_fields = ()

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if self.totals_fields and isinstance(response.data, dict) and "results" in response.data:
            matched = self.filter_queryset(self.get_queryset()).values("pk")
            plain = self.get_queryset().model.objects.filter(pk__in=matched)   # no annotations or joins that repeat rows
            response.data["totals"] = {f: total_of(plain, f, cur) for f, cur in self.totals_fields}
        return response


class CurrentUserFilter(django_filters.BooleanFilter):
    """?<name>=true keeps the rows where `field_name` is the signed-in user."""
    def filter(self, qs, value):
        return qs.filter(**{self.field_name: self.parent.request.user}) if value else qs
