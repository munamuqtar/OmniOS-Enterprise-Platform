import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useFormState } from "../../hooks/useFormState";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { useAuth } from "../../app/providers/auth-context";
import { formatDate, formatMoney, todayIso } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import InfoGrid from "../../components/common/InfoGrid";
import ListSummary, { ListTotals } from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import FormDialog from "../../components/modals/FormDialog";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";
import { TextAreaField, TextField } from "../../components/forms/fields";
import OrderLines from "../sales/OrderLines";

function CreateInvoiceDialog({ order, onClose }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const form = useFormState({ due_date: todayIso(30), notes: "" });
  const create = useApiAction(
    async (body) => unwrap(await api.post(`/finance-orders/${order.id}/create-invoice/`, body)),
    { onSuccess: () => { qc.invalidateQueries({ queryKey: ["/finance-orders/"] }); qc.invalidateQueries({ queryKey: ["/invoices/"] }); } }
  );
  async function submit(e) {
    e.preventDefault();
    const r = await create.run(form.values);
    if (r.ok) navigate(`/finance/invoices/${r.data.id}`); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={`Create invoice for ${order.number}`} formId="fo-invoice" busy={create.busy}
                error={create.error && firstError(create.error)} onClose={onClose} submitLabel="Create invoice">
      <InfoGrid items={[["Customer", order.client_name], ["Project", `${order.project_code} · ${order.project_name}`],
        ["Quotation", order.quote_number], ["Total", <strong key="t">{formatMoney(order.total, order.currency)}</strong>]]} />
      <OrderLines lines={order.lines} currency={order.currency} />
      <form id="fo-invoice" onSubmit={submit}>
        <TextField form={form} name="due_date" label="Due date" type="date" min={todayIso()} required />
        <TextAreaField form={form} name="notes" label="Notes" />
        <p className="muted">The invoice is created as a draft with these lines. Issue it from the invoice page, then record payments as usual.</p>
      </form>
    </FormDialog>
  );
}

export default function FinanceOrdersPage() {
  const list = usePaginatedList("/finance-orders/", { status: "to_invoice" }, { urlState: true });
  const branches = useBranchOptions();
  const navigate = useNavigate();
  const [invoicing, setInvoicing] = useState(null);
  const { hasRole } = useAuth();
  const canInvoice = hasRole("finance", "finance_team");     // Finance employees create invoices from orders too
  const columns = [
    { key: "number", header: "Order" },
    { key: "client_name", header: "Customer" },
    { key: "project_code", header: "Project" },
    { key: "quote_number", header: "Quotation" },
    { key: "created_at", header: "Received", render: (r) => formatDate(r.created_at) },
    { key: "total", header: "Total", render: (r) => formatMoney(r.total, r.currency) },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "actions", header: "", render: (r) => r.status === "to_invoice" ? (canInvoice &&
      <button className="btn btn-primary" onClick={(e) => { e.stopPropagation(); setInvoicing(r); }}>Create invoice</button>
    ) : r.invoice && (
      <button className="btn btn-ghost" onClick={(e) => { e.stopPropagation(); navigate(`/finance/invoices/${r.invoice.id}`); }}>{r.invoice.invoice_number}</button>
    ) },
  ];
  return (
    <>
      <PageHeader title="Orders to invoice" subtitle="Confirmed quotations handed over from Sales." />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search order, customer, project…" />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""} onChange={(v) => list.setFilter("status", v)}
                      options={[{ value: "to_invoice", label: "To invoice" }, { value: "invoiced", label: "Invoiced" }]} />
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""}
                        onChange={(v) => list.setFilter("branch", v)} options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
      </div>
      <ListSummary list={list} noun="orders" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="Nothing to invoice" emptyHint="Orders arrive here when a quotation is confirmed."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      <ListTotals totals={list.totals} labels={{ total: "Order value" }} />
      {invoicing && <CreateInvoiceDialog order={invoicing} onClose={() => setInvoicing(null)} />}
    </>
  );
}
