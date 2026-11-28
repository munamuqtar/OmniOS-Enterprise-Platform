import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useFormState } from "../../hooks/useFormState";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatMoney, todayIso } from "../../utils/format";
import { periodLabel } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import DataTable from "../../components/tables/DataTable";
import FormDialog from "../../components/modals/FormDialog";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";
import { TextAreaField, TextField } from "../../components/forms/fields";
import PayslipView from "./PayslipView";

function EditDraft({ slip, onClose }) {
  const qc = useQueryClient();
  const form = useFormState({ allowances: slip.allowances, deductions: slip.deductions, notes: slip.notes });
  const save = useApiAction(async (body) => unwrap(await api.put(`/payslips/${slip.id}/`, body)),
                            { onSuccess: () => qc.invalidateQueries({ queryKey: ["/payslips/"] }) });
  async function submit(e) {
    e.preventDefault();
    const r = await save.run(form.values);
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={`Edit draft: ${slip.employee_name}, ${periodLabel(slip.period)}`} formId="slip-form" busy={save.busy}
                error={save.error && firstError(save.error)} onClose={onClose} submitLabel="Recalculate and save">
      <form id="slip-form" onSubmit={submit}>
        <p className="muted">Base salary {formatMoney(slip.base_salary, slip.currency)}. Unpaid leave is deducted automatically.</p>
        <TextField form={form} name="allowances" label="Allowances" type="number" min="0" step="0.01" />
        <TextField form={form} name="deductions" label="Deductions" type="number" min="0" step="0.01" />
        <TextAreaField form={form} name="notes" label="Notes" />
      </form>
    </FormDialog>
  );
}

export default function PayrollPage({ mode = "hr" }) {
  const qc = useQueryClient();
  const { hasRole } = useAuth();
  const branches = useBranchOptions();
  const list = usePaginatedList("/payslips/", mode === "finance" ? { status: "confirmed" } : {});
  const [month, setMonth] = useState(todayIso().slice(0, 7));
  const [editing, setEditing] = useState(null);
  const [viewing, setViewing] = useState(null);
  const [notice, setNotice] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["/payslips/"] });
  const generate = useApiAction(async (body) => unwrap(await api.post("/payslips/generate/", body)), { onSuccess: refresh });
  const act = useApiAction(async ({ id, verb }) => unwrap(await api.post(`/payslips/${id}/${verb}/`, {})), { onSuccess: refresh });
  const isHr = hasRole("hr") && mode === "hr";
  const isFinance = hasRole("finance");
  const columns = [
    { key: "employee_name", header: "Employee" },
    { key: "period", header: "Month", render: (r) => periodLabel(r.period) },
    { key: "base_salary", header: "Base", render: (r) => formatMoney(r.base_salary, r.currency) },
    { key: "extras", header: "Allow. / Deduct.", render: (r) => `${formatMoney(r.allowances, r.currency)} / ${formatMoney(Number(r.deductions) + Number(r.unpaid_leave_deduction), r.currency)}` },
    { key: "net_pay", header: "Net pay", render: (r) => <strong>{formatMoney(r.net_pay, r.currency)}</strong> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "actions", header: "", render: (r) => (
      <div className="page-actions" onClick={(e) => e.stopPropagation()}>
        {isHr && r.status === "draft" && <button className="btn btn-ghost" onClick={() => setEditing(r)}>Edit</button>}
        {isHr && r.status === "draft" && <button className="btn btn-primary" disabled={act.busy} onClick={() => act.run({ id: r.id, verb: "confirm" })}>Confirm</button>}
        {isFinance && r.status === "confirmed" && <button className="btn btn-primary" disabled={act.busy} onClick={() => act.run({ id: r.id, verb: "pay" })}>Mark paid</button>}
      </div>
    ) },
  ];
  async function runGenerate() {
    setNotice("");
    const r = await generate.run({ period: month, branch: list.filters.branch || undefined });
    if (r.ok) setNotice(`${r.data.created} payslip(s) created for ${periodLabel(month)}, ${r.data.skipped} skipped (already there or hired later).`);
  }
  return (
    <>
      <PageHeader title="Payroll" subtitle={mode === "finance" ? "Confirmed payslips waiting for payment (simulated)." : "Monthly payslips: generate, adjust, confirm. Finance pays."}
                  actions={isHr && (
                    <div className="page-actions">
                      <input className="input" type="month" aria-label="Month" value={month} onChange={(e) => setMonth(e.target.value)} />
                      <button className="btn btn-primary" disabled={generate.busy} onClick={runGenerate}>Generate drafts</button>
                    </div>
                  )} />
      {notice && <div className="banner success">{notice}</div>}
      {(generate.error || act.error) && <div className="banner error" role="alert">{firstError(generate.error || act.error)}</div>}
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search employee…" />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""} onChange={(v) => list.setFilter("status", v)}
                      options={[{ value: "draft", label: "Draft" }, { value: "confirmed", label: "Confirmed" }, { value: "paid", label: "Paid" }]} />
        <label className="inline-field">Month <input className="input" type="month" value={list.filters.period ?? ""} onChange={(e) => list.setFilter("period", e.target.value)} /></label>
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""}
                        onChange={(v) => list.setFilter("branch", v)} options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
      </div>
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch} onRowClick={setViewing}
                 emptyTitle="No payslips" emptyHint={isHr ? "Pick a month and generate the drafts." : "Confirmed payslips appear here."}
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      {editing && <EditDraft slip={editing} onClose={() => setEditing(null)} />}
      {viewing && <PayslipView slip={viewing} onClose={() => setViewing(null)} />}
    </>
  );
}
