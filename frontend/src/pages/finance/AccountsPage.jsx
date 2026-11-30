import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useFormState } from "../../hooks/useFormState";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatMoney } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import FormDialog from "../../components/modals/FormDialog";
import ListSummary, { ListTotals } from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";
import { SelectField, TextField } from "../../components/forms/fields";

const ACTIVE = [{ value: "true", label: "Active" }, { value: "false", label: "Inactive" }];

/** Super Admin only: create or edit a bank account. Balances are never typed in: they come from the payments. */
function AccountForm({ account, onClose }) {
  const qc = useQueryClient();
  const branches = useBranchOptions();
  const form = useFormState({
    name: account?.name ?? "", account_number: account?.account_number ?? "", currency: account?.currency ?? "USD",
    branch: account?.branch ?? (branches.length === 1 ? branches[0].id : ""),
    opening_balance: account?.opening_balance ?? "0.00", active: account?.active ?? true,
  });
  const save = useApiAction(
    async (body) => unwrap(account ? await api.put(`/bank-accounts/${account.id}/`, body) : await api.post("/bank-accounts/", body)),
    { onSuccess: () => qc.invalidateQueries({ queryKey: ["/bank-accounts/"] }) }
  );
  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.name.trim()) errors.name = "Enter the account name.";
    if (!/^[A-Za-z]{3}$/.test(v.currency.trim())) errors.currency = "Use a three-letter currency code, for example USD.";
    if (!v.branch) errors.branch = "Pick the branch.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await save.run({ ...v, currency: v.currency.trim().toUpperCase() });
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={account ? `Edit ${account.name}` : "New bank account"} formId="account-form" busy={save.busy}
                error={save.error && firstError(save.error)} onClose={onClose} submitLabel="Save account">
      <form id="account-form" onSubmit={submit} noValidate>
        <TextField form={form} name="name" label="Name" required hint='For example "My Bank" or "Salaam Bank".' />
        <TextField form={form} name="account_number" label="Account number" />
        <div className="form-row">
          <TextField form={form} name="currency" label="Currency" required maxLength={3} />
          <TextField form={form} name="opening_balance" label="Opening balance" type="number" min="0" step="0.01" required />
        </div>
        <SelectField form={form} name="branch" label="Branch" required options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        <label className="check">
          <input type="checkbox" checked={!!form.values.active} onChange={(e) => form.set("active", e.target.checked)} /> Active (can receive payments)
        </label>
      </form>
    </FormDialog>
  );
}

/** Finance > Accounts. The Finance role reads its branches' accounts and balances; only a Super Admin edits. */
export default function AccountsPage() {
  const { isSuperAdmin } = useAuth();
  const navigate = useNavigate();
  const branches = useBranchOptions();
  const list = usePaginatedList("/bank-accounts/", {}, { urlState: true });
  const [editing, setEditing] = useState(null);       // null | "new" | account
  const columns = [
    { key: "name", header: "Account" },
    { key: "account_number", header: "Number", render: (r) => r.account_number || "—" },
    { key: "branch_name", header: "Branch" },
    { key: "opening_balance", header: "Opening", render: (r) => formatMoney(r.opening_balance, r.currency) },
    { key: "received", header: "Received", render: (r) => formatMoney(r.received, r.currency) },
    { key: "balance", header: "Balance", render: (r) => <strong data-balance={r.id}>{formatMoney(r.balance, r.currency)}</strong> },
    { key: "active", header: "Status", render: (r) => <StatusBadge status={r.active ? "active" : "inactive"} /> },
    ...(isSuperAdmin ? [{ key: "edit", header: "", render: (r) => (
      <button className="btn btn-ghost" onClick={(e) => { e.stopPropagation(); setEditing(r); }}>Edit</button>) }] : []),
  ];
  return (
    <>
      <PageHeader title="Bank accounts" subtitle="Balances are the opening balance plus confirmed payments (simulated)."
                  actions={isSuperAdmin && <button className="btn btn-primary" onClick={() => setEditing("new")}>New account</button>} />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search name or number…" />
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""}
                        onChange={(v) => list.setFilter("branch", v)} options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
        <FilterSelect label="Status" allLabel="Active and inactive" value={list.filters.active ?? ""}
                      onChange={(v) => list.setFilter("active", v)} options={ACTIVE} />
      </div>
      <ListSummary list={list} noun="accounts" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 onRowClick={(r) => navigate(`/finance/accounts/${r.id}`)}
                 emptyTitle="No bank accounts" emptyHint={isSuperAdmin ? "Create the first account." : "A Super Admin creates the accounts."}
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      <ListTotals totals={list.totals} labels={{ balance: "Balance" }} />
      {editing && <AccountForm account={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
