import { Link, useLocation } from "react-router-dom";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { PAGE_STATE_PARAMS } from "../../hooks/usePaginatedList";
import { describeFilters } from "../../utils/filters";
import { formatMoney, formatNumber } from "../../utils/format";

/** Above a list: how many rows match, which filters are on, and a link that clears them. */
export default function ListSummary({ list, noun = "results" }) {
  const branches = useBranchOptions();
  const { pathname, search } = useLocation();
  const chips = describeFilters(list.activeFilters ?? {}, (id) => branches.find((b) => b.id === id)?.name);
  const keep = new URLSearchParams();
  const current = new URLSearchParams(search);
  PAGE_STATE_PARAMS.forEach((k) => { if (current.get(k)) keep.set(k, current.get(k)); });
  const hasUrlFilters = [...current.keys()].some((k) => !PAGE_STATE_PARAMS.includes(k) && k !== "page" && k !== "search");
  return (
    <div className="list-summary" role="status" aria-live="polite">
      <strong>{list.isLoading ? "…" : formatNumber(list.count)}</strong> <span>{noun}</span>
      {chips.length > 0 && <span className="muted"> · </span>}
      {chips.map((c) => <span key={c.key} className="chip">{c.text}</span>)}
      {hasUrlFilters && (
        <Link className="clear-filters" to={{ pathname, search: keep.toString() ? `?${keep}` : "" }}>Clear filters</Link>
      )}
    </div>
  );
}

/** Below a list: the totals of every matching row (all pages), as the server computed them. */
export function ListTotals({ totals, labels }) {
  if (!totals) return null;
  const entries = Object.entries(labels).filter(([field]) => field in totals);
  if (!entries.length) return null;
  const show = (v) => (Array.isArray(v) ? (v.length ? v.map((r) => formatMoney(r.amount, r.currency)).join(" · ") : "0.00")
    : formatNumber(v));
  return (
    <div className="list-totals" aria-label="Totals of the filtered list">
      {entries.map(([field, label]) => (
        <span key={field}><span className="muted">{label}</span> <strong data-total={field}>{show(totals[field])}</strong></span>
      ))}
    </div>
  );
}
