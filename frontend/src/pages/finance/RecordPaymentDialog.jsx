import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { formatMoney, titleCase, todayIso } from "../../utils/format";
import FormDialog from "../../components/modals/FormDialog";
import { SelectField, TextAreaField, TextField } from "../../components/forms/fields";

const METHODS = ["bank_transfer", "cash", "mobile_money", "card", "cheque"].map((v) => ({ value: v, label: titleCase(v) }));

/**
 * Record a payment on an invoice. The bank account is required: active accounts of the invoice's branch in the
 * invoice's currency (the selector returns id and name only, no balances). The Finance role chooses whether it
 * counts now; a Finance-department employee's payment is always Pending until the Finance role confirms it.
 */
export default function RecordPaymentDialog({ invoice, onClose }) {
  const qc = useQueryClient();
  const { hasRole } = useAuth();
  const isManager = hasRole("finance");
  const banks = useQuery({
    queryKey: ["/bank-accounts/", "selector", invoice.branch, invoice.currency],
    queryFn: async () => unwrap(await api.get("/bank-accounts/selector/", { params: { branch: invoice.branch, currency: invoice.currency } })),
  });
  const options = (banks.data ?? []).map((b) => ({ value: b.id, label: b.name }));
  const form = useFormState({ amount: invoice.balance, method: "bank_transfer", reference: "", payment_date: todayIso(),
                              notes: "", initial_status: "confirmed", bank_account: "" });
  const save = useApiAction(async (body) => unwrap(await api.post("/payments/", body)), {
    onSuccess: () => ["/invoices/", "/payments/", "/bank-accounts/", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });
  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.bank_account) errors.bank_account = "Choose the bank account that received the money.";
    if (!(Number(v.amount) > 0)) errors.amount = "Amount must be greater than zero.";
    else if (Number(v.amount) > Number(invoice.balance)) {
      errors.amount = `Amount exceeds the outstanding balance of ${formatMoney(invoice.balance, invoice.currency)}. Overpayments are not allowed.`;
    }
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await save.run({ ...v, invoice: invoice.id, ...(isManager ? {} : { initial_status: "pending" }) });
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={`Record payment for ${invoice.invoice_number}`} formId="payment-form" busy={save.busy}
                error={save.error?.message} onClose={onClose} submitLabel="Record payment">
      <form id="payment-form" onSubmit={submit} noValidate>
        <p className="muted">Outstanding balance: <strong>{formatMoney(invoice.balance, invoice.currency)}</strong>. Payments are simulated records, no real money moves.</p>
        <TextField form={form} name="amount" label="Amount" type="number" min="0.01" step="0.01" max={invoice.balance} required />
        <SelectField form={form} name="bank_account" label="Bank account" options={options} required
                     placeholder={banks.isLoading ? "Loading…" : "— choose the bank —"}
                     hint={!banks.isLoading && !options.length
                       ? `No active ${invoice.currency} account in this branch. A Super Admin can add one.`
                       : `Active ${invoice.currency} accounts of this branch.`} />
        <SelectField form={form} name="method" label="Method" options={METHODS} required />
        <TextField form={form} name="reference" label="Transaction reference" required />
        <TextField form={form} name="payment_date" label="Payment date" type="date" max={todayIso()} required />
        {isManager ? (
          <SelectField form={form} name="initial_status" label="Status"
                       options={[{ value: "confirmed", label: "Confirmed (counts now)" }, { value: "pending", label: "Pending (awaiting confirmation)" }]} required />
        ) : <p className="muted" role="note">Recorded as Pending: a Finance manager confirms it, then it counts in the invoice and the bank.</p>}
        <TextAreaField form={form} name="notes" label="Notes" />
      </form>
    </FormDialog>
  );
}
