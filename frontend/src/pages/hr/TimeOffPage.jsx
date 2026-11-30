import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate } from "../../utils/format";
import { TIME_OFF_TYPES } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ListSummary from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import ConfirmDialog from "../../components/modals/ConfirmDialog";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";

const STATUSES = ["pending", "approved", "rejected", "cancelled"].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }));

export default function TimeOffPage() {
  const qc = useQueryClient();
  const list = usePaginatedList("/time-off/", { status: "pending" }, { urlState: true });
  const [rejecting, setRejecting] = useState(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["/time-off/"] });
  const approve = useApiAction(async (id) => unwrap(await api.post(`/time-off/${id}/approve/`)), { onSuccess: refresh });
  const reject = useApiAction(async ({ id, reason }) => unwrap(await api.post(`/time-off/${id}/reject/`, { reason })), { onSuccess: refresh });
  const columns = [
    { key: "employee_name", header: "Employee" },
    { key: "type_label", header: "Type" },
    { key: "dates", header: "Dates", render: (r) => `${formatDate(r.start_date)} – ${formatDate(r.end_date)}` },
    { key: "days", header: "Days" },
    { key: "reason", header: "Reason" },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "actions", header: "", render: (r) => r.status === "pending" ? (
      <div className="page-actions">
        <button className="btn btn-primary" disabled={approve.busy} onClick={() => approve.run(r.id)}>Approve</button>
        <button className="btn btn-danger" onClick={() => setRejecting(r)}>Reject</button>
      </div>
    ) : (r.decision_reason || r.decided_by_name || "—") },
  ];
  return (
    <>
      <PageHeader title="Time off" subtitle="Requests from your branches. You cannot decide on your own." />
      {approve.error && <div className="banner error" role="alert">{firstError(approve.error)}</div>}
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search employee or reason…" />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""} onChange={(v) => list.setFilter("status", v)} options={STATUSES} />
        <FilterSelect label="Type" allLabel="All types" value={list.filters.type ?? ""} onChange={(v) => list.setFilter("type", v)} options={TIME_OFF_TYPES} />
      </div>
      <ListSummary list={list} noun="requests" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="Nothing here" emptyHint="Pending requests from your branches appear here."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      <ConfirmDialog open={!!rejecting} title={`Reject ${rejecting?.employee_name}'s request`} danger requireReason confirmLabel="Reject"
                     message="The employee sees your reason." busy={reject.busy} error={reject.error && firstError(reject.error)}
                     onCancel={() => setRejecting(null)}
                     onConfirm={async (reason) => { const r = await reject.run({ id: rejecting.id, reason }); if (r.ok) setRejecting(null); }} />
    </>
  );
}
