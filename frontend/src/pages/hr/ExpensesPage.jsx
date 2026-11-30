import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatMoney } from "../../utils/format";
import { EXPENSE_CATEGORIES, downloadProtected } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ListSummary from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import ConfirmDialog from "../../components/modals/ConfirmDialog";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";

const STATUSES = ["submitted", "approved", "rejected", "reimbursed", "draft"].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }));

/** HR approves general expenses, project managers their projects' expenses, Finance reimburses approved ones. */
export default function ExpensesPage({ mode = "hr", projectId }) {
  const qc = useQueryClient();
  const { hasRole } = useAuth();
  const initial = projectId ? { project: projectId } : { status: mode === "finance" ? "approved" : "submitted" };
  const list = usePaginatedList("/expenses/", initial, { urlState: !projectId });   // embedded in a project: no URL filters
  const [rejecting, setRejecting] = useState(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["/expenses/"] });
  const act = useApiAction(async ({ id, verb, body }) => unwrap(await api.post(`/expenses/${id}/${verb}/`, body ?? {})), { onSuccess: refresh });
  const canReimburse = hasRole("finance");
  const columns = [
    { key: "employee_name", header: "Employee" },
    { key: "date", header: "Date", render: (r) => formatDate(r.date) },
    { key: "category_label", header: "Category" },
    { key: "description", header: "Description" },
    { key: "amount", header: "Amount", render: (r) => formatMoney(r.amount, r.currency) },
    ...(projectId ? [] : [{ key: "project_code", header: "Project", render: (r) => r.project_code ?? "—" }]),
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "actions", header: "", render: (r) => (
      <div className="page-actions">
        {r.has_receipt && <button className="btn btn-ghost" onClick={() => downloadProtected(api, `/expenses/${r.id}/receipt/`)}>Receipt</button>}
        {r.can_decide && <button className="btn btn-primary" disabled={act.busy} onClick={() => act.run({ id: r.id, verb: "approve" })}>Approve</button>}
        {r.can_decide && <button className="btn btn-danger" onClick={() => setRejecting(r)}>Reject</button>}
        {canReimburse && r.status === "approved" && (
          <button className="btn btn-primary" disabled={act.busy} onClick={() => act.run({ id: r.id, verb: "reimburse" })}>Mark reimbursed</button>
        )}
        {r.status === "rejected" && <small className="muted">{r.reject_reason}</small>}
        {r.status === "reimbursed" && <small className="muted">{r.reimbursement_reference}</small>}
      </div>
    ) },
  ];
  const table = (
    <>
      {act.error && <div className="banner error" role="alert">{firstError(act.error)}</div>}
      {!projectId && <ListSummary list={list} noun="expenses" />}
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="No expenses" emptyHint={projectId ? "Expenses booked on this project appear here." : "Change the filters to see other statuses."}
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      <ConfirmDialog open={!!rejecting} title="Reject expense" danger requireReason confirmLabel="Reject"
                     message="The employee sees your reason and can correct and resubmit the expense."
                     busy={act.busy} error={act.error && firstError(act.error)} onCancel={() => setRejecting(null)}
                     onConfirm={async (reason) => { const r = await act.run({ id: rejecting.id, verb: "reject", body: { reason } }); if (r.ok) setRejecting(null); }} />
    </>
  );
  if (projectId) return table;
  return (
    <>
      <PageHeader title="Expenses" subtitle={mode === "finance" ? "Approved expenses waiting to be reimbursed." : "Claims to approve. Project expenses are approved by their project manager."} />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search employee or description…" />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""} onChange={(v) => list.setFilter("status", v)} options={STATUSES} />
        <FilterSelect label="Category" allLabel="All categories" value={list.filters.category ?? ""} onChange={(v) => list.setFilter("category", v)} options={EXPENSE_CATEGORIES} />
      </div>
      {table}
    </>
  );
}
