import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useDetail } from "../../hooks/useDetail";
import { useFormState } from "../../hooks/useFormState";
import { calcTaxedTotals } from "../../utils/money";
import { firstError, parseApiError } from "../../utils/errors";
import { formatMoney, todayIso } from "../../utils/format";
import { UNITS, validateNewCustomer } from "../../utils/workflow";
import PageHeader from "../../components/common/PageHeader";
import ErrorBanner from "../../components/common/ErrorBanner";
import EmptyState from "../../components/common/EmptyState";
import { Spinner } from "../../components/common/Spinner";
import { SelectField, TextAreaField, TextField } from "../../components/forms/fields";
import CustomerCombobox from "./CustomerCombobox";

const blankItem = () => ({ description: "", quantity: "1", unit: "hours", unit_price: "", tax: "" });

function useBranchTaxes(branch) {
  const q = useQuery({
    queryKey: ["/taxes/", "options", branch], enabled: !!branch,
    queryFn: async () => unwrap(await api.get("/taxes/", { params: { branch, active: true } })).results,
  });
  return q.data ?? [];
}

/** Server errors for one line arrive as errors.items[n].field. */
const lineError = (errors, i, field) => {
  const raw = errors?.items;
  if (!raw || typeof raw === "string") return null;
  return raw[i]?.[field] ?? null;
};

function QuoteForm({ quote, preset }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const branches = useBranchOptions();
  const form = useFormState({
    client: quote?.client ?? preset.client ?? "", opportunity: quote?.opportunity ?? preset.opportunity ?? "",
    customer_name: quote?.customer_name ?? preset.name ?? "", customer_email: quote?.customer_email ?? preset.email ?? "",
    branch: quote?.branch ?? (branches.length === 1 ? branches[0].id : ""),
    currency: quote?.currency ?? "USD", valid_until: quote?.valid_until ?? todayIso(30),
    payment_terms: quote?.payment_terms ?? "", notes: quote?.notes ?? "", discount: quote?.discount ?? "0",
  });
  const [items, setItems] = useState(
    quote?.items?.length
      ? quote.items.map((i) => ({ description: i.description, quantity: i.quantity, unit: i.unit, unit_price: i.unit_price, tax: i.tax ?? "" }))
      : [blankItem()]
  );
  const [serverErrors, setServerErrors] = useState({});
  const taxes = useBranchTaxes(form.values.branch);
  const rateOf = (item) => taxes.find((t) => t.id === item.tax)?.rate ?? (item.tax ? 0 : quote?.tax_rate ?? 0);
  const totals = calcTaxedTotals(items, form.values.discount, rateOf);
  const currency = form.values.currency || "USD";
  const save = useApiAction(
    async (body) => unwrap(quote ? await api.put(`/quotes/${quote.id}/`, body) : await api.post("/quotes/", body)),
    { onSuccess: () => qc.invalidateQueries({ queryKey: ["/quotes/"] }) }
  );
  const setItem = (i, key, value) => setItems((rows) => rows.map((r, n) => (n === i ? { ...r, [key]: value } : r)));

  // The customer: an existing one (fills name and email) or a new one typed in, created with the quotation.
  const [customer, setCustomer] = useState(() => {
    const id = quote?.client ?? preset.client;
    return id ? { mode: "existing", id, name: quote?.client_name ?? preset.name ?? "", email: quote?.customer_email ?? preset.email ?? "" } : null;
  });
  const [customerErrors, setCustomerErrors] = useState({});
  const chooseCustomer = (c) => {
    setCustomer(c);
    setCustomerErrors({});
    if (c?.mode === "existing") {
      form.setValues((v) => ({ ...v, client: c.id, customer_name: c.name, customer_email: c.email ?? "", branch: v.branch || c.branch || "" }));
    } else {
      form.setValues((v) => ({ ...v, client: "", customer_name: "", customer_email: "" }));
    }
  };
  const isNew = customer?.mode === "new";

  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (isNew) {
      const ce = validateNewCustomer(customer);
      setCustomerErrors(ce);
      if (Object.keys(ce).length) return;
    } else if (!v.client) {
      setCustomerErrors({ client: "Select a customer, or choose Create new customer." });
      return;
    }
    if (!v.valid_until || v.valid_until < todayIso()) errors.valid_until = "The expiration date must be today or later.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await save.run({
      ...(isNew ? { new_customer: { name: customer.name.trim(), email: customer.email.trim(), phone: customer.phone.trim() } }
               : { client: v.client, customer_name: v.customer_name, customer_email: v.customer_email }),
      opportunity: v.opportunity || null, branch: v.branch, currency: currency.toUpperCase(), valid_until: v.valid_until,
      payment_terms: v.payment_terms, notes: v.notes, discount: v.discount || "0",
      tax_rate: quote?.tax_rate ?? "0",
      items: items.map((it) => ({ ...it, tax: it.tax || null })),
    });
    if (r.ok) navigate(`/sales/quotations/${r.data.id}`);
    else {
      const raw = r.error.raw ?? {};
      setServerErrors(raw);
      form.setErrors(r.error.fields);
      const nc = raw.new_customer && !Array.isArray(raw.new_customer) ? raw.new_customer : {};
      setCustomerErrors({ ...Object.fromEntries(Object.entries(nc).map(([k, m]) => [k, [].concat(m).join(" ")])),
                          ...(raw.client ? { client: [].concat(raw.client).join(" ") } : {}) });
    }
  }
  const generalItemsError = typeof form.errors.items === "string" && !Array.isArray(serverErrors.items) ? form.errors.items : null;

  return (
    <form onSubmit={submit} noValidate>
      <ErrorBanner message={save.error && firstError(save.error)} />
      <div className="section-grid">
        <section className="card">
          <h3>Customer</h3>
          <CustomerCombobox value={customer} onChange={chooseCustomer} branch={form.values.branch}
                            allowNew={!quote && !form.values.opportunity} errors={customerErrors}
                            existing={serverErrors.existing_customer} />
          {!isNew && (
            <>
              <TextField form={form} name="customer_name" label="Customer name" hint="Filled from the customer." />
              <TextField form={form} name="customer_email" label="Customer email" type="email" />
            </>
          )}
          {branches.length > 1 && (
            <SelectField form={form} name="branch" label="Branch" required
                         options={branches.map((b) => ({ value: b.id, label: b.name }))} />
          )}
          {form.values.opportunity && <p className="muted">Linked to an approved opportunity.</p>}
        </section>
        <section className="card">
          <h3>Terms</h3>
          <TextField form={form} name="valid_until" label="Expiration date" type="date" min={todayIso()} required />
          <TextField form={form} name="currency" label="Currency" maxLength={3} required />
          <TextField form={form} name="payment_terms" label="Payment terms" />
          <TextAreaField form={form} name="notes" label="Notes" />
        </section>
      </div>

      <section className="card panel-gap">
        <h3>Order lines</h3>
        {generalItemsError && <p className="error-text" role="alert">{generalItemsError}</p>}
        {!taxes.length && form.values.branch && <p className="muted">This branch has no active taxes. A Super Admin can add them in Settings, Taxes.</p>}
        <div className="items-editor">
          <div className="items-head taxed"><span>Description</span><span>Qty</span><span>Unit</span><span>Unit price</span><span>Tax</span><span>Line total</span><span /></div>
          {items.map((it, i) => (
            <div key={i}>
              <div className="items-row taxed">
                <input className="input" aria-label={`Description ${i + 1}`} value={it.description} required
                       onChange={(e) => setItem(i, "description", e.target.value)} />
                <input className="input" aria-label={`Quantity ${i + 1}`} type="number" min="0.01" step="0.01" value={it.quantity} required
                       onChange={(e) => setItem(i, "quantity", e.target.value)} />
                <select className="input" aria-label={`Unit ${i + 1}`} value={it.unit} onChange={(e) => setItem(i, "unit", e.target.value)}>
                  {UNITS.map((u) => <option key={u.value} value={u.value}>{u.label}</option>)}
                </select>
                <input className="input" aria-label={`Unit price ${i + 1}`} type="number" min="0" step="0.01" value={it.unit_price} required
                       onChange={(e) => setItem(i, "unit_price", e.target.value)} />
                <select className="input" aria-label={`Tax ${i + 1}`} value={it.tax} onChange={(e) => setItem(i, "tax", e.target.value)}>
                  <option value="">No tax</option>
                  {taxes.map((t) => <option key={t.id} value={t.id}>{t.name} ({Number(t.rate)}%)</option>)}
                </select>
                <span>{formatMoney(totals.lines[i], currency)}</span>
                <button type="button" className="btn btn-ghost" disabled={items.length === 1}
                        onClick={() => setItems((rows) => rows.filter((_, n) => n !== i))}>Remove</button>
              </div>
              {["description", "quantity", "unit_price", "tax"].map((f) => lineError(serverErrors, i, f) && (
                <small key={f} className="error-text" role="alert">Line {i + 1}: {String(lineError(serverErrors, i, f))}</small>
              ))}
            </div>
          ))}
        </div>
        <button type="button" className="btn btn-ghost" onClick={() => setItems((rows) => [...rows, blankItem()])}>Add line</button>

        <div className="totals">
          <TextField form={form} name="discount" label="Discount (amount)" type="number" min="0" step="0.01" />
          <dl className="info-grid">
            <div><dt>Untaxed</dt><dd>{formatMoney(totals.subtotal, currency)}</dd></div>
            <div><dt>Tax</dt><dd>{formatMoney(totals.tax, currency)}</dd></div>
            <div><dt>Total (estimate)</dt><dd><strong>{formatMoney(totals.total, currency)}</strong></dd></div>
          </dl>
          {totals.discountTooHigh && <p className="error-text" role="alert">The discount cannot be more than the subtotal.</p>}
          <small className="muted">The server recalculates every total when you save.</small>
        </div>
      </section>

      <div className="page-actions">
        <Link className="btn btn-ghost" to={quote ? `/sales/quotations/${quote.id}` : "/sales/quotations"}>Cancel</Link>
        <button className="btn btn-primary" disabled={save.busy}>{save.busy ? "Saving…" : "Save quotation"}</button>
      </div>
    </form>
  );
}

export default function QuoteFormPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const existing = useDetail("/quotes/", id);

  if (existing.isLoading) return <Spinner />;
  if (existing.error) return <ErrorBanner message={parseApiError(existing.error).message} onRetry={existing.refetch} />;
  const q = existing.data;
  if (q && !["draft", "rejected", "expired"].includes(q.status)) {
    return (
      <EmptyState title="This quotation cannot be edited" hint="Only draft, rejected or expired quotations can be changed.">
        <Link className="btn btn-primary" to={`/sales/quotations/${q.id}`}>Back to the quotation</Link>
      </EmptyState>
    );
  }
  const preset = { client: params.get("client"), name: params.get("name"), email: params.get("email"),
                   opportunity: params.get("opportunity") };
  return (
    <>
      <PageHeader title={q ? `Edit ${q.quote_number}` : "New quotation"} />
      <QuoteForm key={q?.id ?? "new"} quote={q} preset={preset} />
    </>
  );
}
