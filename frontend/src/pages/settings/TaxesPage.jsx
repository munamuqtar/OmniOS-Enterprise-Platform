import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useFormState } from "../../hooks/useFormState";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { parseApiError } from "../../utils/errors";
import { formatNumber } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import DataTable from "../../components/tables/DataTable";
import FormDialog from "../../components/modals/FormDialog";
import { FilterSelect } from "../../components/forms/SearchBox";
import { SelectField, TextField } from "../../components/forms/fields";

function TaxForm({ tax, onClose }) {
  const qc = useQueryClient();
  const branches = useBranchOptions();
  const form = useFormState({ name: tax?.name ?? "", rate: tax?.rate ?? "", branch: tax?.branch ?? "", active: tax?.active ?? true });
  const save = useApiAction(
    async (body) => unwrap(tax ? await api.put(`/taxes/${tax.id}/`, body) : await api.post("/taxes/", body)),
    { onSuccess: () => qc.invalidateQueries({ queryKey: ["/taxes/"] }) }
  );
  async function submit(e) {
    e.preventDefault();
    const r = await save.run({ ...form.values, active: !!form.values.active });
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={tax ? `Edit ${tax.name}` : "New tax"} formId="tax-form" busy={save.busy} error={save.error?.message}
                onClose={onClose} submitLabel="Save">
      <form id="tax-form" onSubmit={submit}>
        <TextField form={form} name="name" label="Name" required placeholder="VAT" />
        <TextField form={form} name="rate" label="Rate (%)" type="number" min="0" max="100" step="0.01" required />
        <SelectField form={form} name="branch" label="Branch" required options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        <label className="check"><input type="checkbox" checked={!!form.values.active}
               onChange={(e) => form.set("active", e.target.checked)} /> Active (Sales can pick it)</label>
      </form>
    </FormDialog>
  );
}

export default function TaxesPage() {
  const list = usePaginatedList("/taxes/");
  const branches = useBranchOptions();
  const [editing, setEditing] = useState(null);
  const columns = [
    { key: "name", header: "Tax" },
    { key: "rate", header: "Rate", render: (r) => `${formatNumber(r.rate)}%` },
    { key: "branch_name", header: "Branch" },
    { key: "active", header: "Status", render: (r) => <StatusBadge status={r.active ? "active" : "inactive"} /> },
  ];
  return (
    <>
      <PageHeader title="Taxes" subtitle="Tax rates per branch. Sales can only pick the active taxes of their own branch."
                  actions={<button className="btn btn-primary" onClick={() => setEditing("new")}>New tax</button>} />
      <div className="filters">
        <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""}
                      onChange={(v) => list.setFilter("branch", v)} options={branches.map((b) => ({ value: b.id, label: b.name }))} />
      </div>
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch} onRowClick={setEditing}
                 emptyTitle="No taxes yet" emptyHint="Add at least one tax per branch so Sales can use it on quotations."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      {editing && <TaxForm tax={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
