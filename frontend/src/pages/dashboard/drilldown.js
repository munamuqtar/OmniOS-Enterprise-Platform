import { canOpen } from "../../app/screens";
import { formatKpi } from "../../utils/format";

/**
 * The link for one dashboard card, from the server's drill-down spec (see backend apps/reports/drilldown.py),
 * or null when the card has no list behind it or the user may not open that page.
 */
export function cardLink(spec, value, label, hasRole) {
  if (!spec || !canOpen(spec.path, hasRole)) return null;
  const query = new URLSearchParams({ ...spec.view, ...spec.params }).toString();
  return {
    to: query ? `${spec.path}?${query}` : spec.path,
    ariaLabel: spec.total ? `View ${spec.noun}, ${label.toLowerCase()} ${formatKpi(value)}` : `View ${formatKpi(value)} ${spec.noun}`,
  };
}
