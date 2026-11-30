import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatMoney } from "../../utils/format";
import { downloadProtected } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ListSummary from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import ExpenseForm from "./ExpenseForm";

export default function MyExpensesPage() {
  const qc = useQueryClient();
  const list = usePaginatedList("/expenses/", {}, { urlState: true });
  const [editing, setEditing] = useState(null);
  const submit = useApiAction(async (id) => unwrap(await api.post(`/expenses/${id}/submit/`)),
                              { onSuccess: () => qc.invalidateQueries({ queryKey: ["/expenses/"] }) });
  const editable = (r) => ["draft", "rejected"].includes(r.status);
  const columns = [
    { key: "date", header: "Date", render: (r) => formatDate(r.date) },
    { key: "category_label", header: "Category" },
    { key: "description", header: "Description" },
    { key: "amount", header: "Amount", render: (r) => formatMoney(r.amount, r.currency) },
    { key: "project_code", header: "Project", render: (r) => r.project_code ?? "—" },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "note", header: "Note", render: (r) => r.reject_reason || r.reimbursement_reference || "—" },
    { key: "actions", header: "", render: (r) => (
      <div className="page-actions">
        {r.has_receipt && <button className="btn btn-ghost" onClick={(e) => { e.stopPropagation(); downloadProtected(api, `/expenses/${r.id}/receipt/`); }}>Receipt</button>}
        {editable(r) && <button className="btn btn-ghost" onClick={(e) => { e.stopPropagation(); setEditing(r); }}>Edit</button>}
        {editable(r) && <button className="btn btn-primary" disabled={submit.busy} onClick={(e) => { e.stopPropagation(); submit.run(r.id); }}>Submit</button>}
      </div>
    ) },
  ];
  return (
    <>
      <PageHeader title="My expenses" subtitle="Draft, submit, and follow your claims until they are reimbursed."
                  actions={<button className="btn btn-primary" onClick={() => setEditing("new")}>New expense</button>} />
      {submit.error && <div className="banner error" role="alert">{firstError(submit.error)}</div>}
      <ListSummary list={list} noun="expenses" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="No expenses yet" emptyHint="Add an expense and submit it for approval."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      {editing && <ExpenseForm expense={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
