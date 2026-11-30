import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { formatMoney, titleCase, todayIso } from "../../utils/format";
import FormDialog from "../../components/modals/FormDialog";
import { SelectField, TextAreaField, TextField } from "../../components/forms/fields";

const METHODS = ["cash", "bank_transfer", "mobile_money", "card", "cheque"].map((v) => ({ value: v, label: titleCase(v) }));
const newKey = () => (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`).replace(/-/g, "");

/**
 * Register payment on an Unpaid or Partial invoice: recorded and confirmed at once (simulated, no gateway).
 * Amount defaults to the remaining balance; the bank account is required (the invoice's branch and currency).
 * One dialog sends one key, so a double click or a resent request never records a second payment.
 */
export default function RegisterPaymentDialog({ invoice, onClose, onPaid }) {
  const qc = useQueryClient();
  const [key] = useState(newKey);
  const sending = useRef(false);                                // set at once, unlike React state, so a double click sends once
  const banks = useQuery({
    queryKey: ["/bank-accounts/", "selector", invoice.branch, invoice.currency],
    queryFn: async () => unwrap(await api.get("/bank-accounts/selector/", { params: { branch: invoice.branch, currency: invoice.currency } })),
  });
  const options = (banks.data ?? []).map((b) => ({ value: b.id, label: b.name }));
  const form = useFormState({ amount: invoice.balance, payment_date: todayIso(), method: "cash", reference: "", notes: "", bank_account: "" });
  const save = useApiAction(async (body) => unwrap(await api.post(`/invoices/${invoice.id}/register-payment/`, body)), {
    onSuccess: () => ["/invoices/", "/payments/", "/bank-accounts/", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });
  async function submit(e) {
    e.preventDefault();
    if (sending.current) return;                                // a double click sends nothing more
    const v = form.values;
    const errors = {};
    const amount = Number(v.amount);
    if (!(amount > 0)) errors.amount = "Amount must be greater than zero.";
    else if (amount > Number(invoice.balance)) {
      errors.amount = `Amount exceeds the outstanding balance of ${formatMoney(invoice.balance, invoice.currency)}. Overpayments are not allowed.`;
    }
    if (!v.payment_date) errors.payment_date = "Enter the payment date.";
    else if (v.payment_date > todayIso()) errors.payment_date = "Payment date cannot be in the future.";
    if (!v.bank_account) errors.bank_account = "Choose the bank account that received the money.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    sending.current = true;
    const r = await save.run({ ...v, idempotency_key: key });
    sending.current = false;
    if (r.ok) { onPaid?.(r.data); onClose(); } else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={`Register payment: ${invoice.invoice_number}`} formId="register-payment" busy={save.busy}
                error={save.error?.message} onClose={onClose} submitLabel="Register payment">
      <form id="register-payment" onSubmit={submit} noValidate>
        <p className="muted">Remaining balance: <strong data-testid="remaining">{formatMoney(invoice.balance, invoice.currency)}</strong>.
          The payment is confirmed at once. Payments are simulated records, no real money moves.</p>
        <TextField form={form} name="amount" label="Amount" type="number" min="0.01" step="0.01" max={invoice.balance} required />
        <div className="form-row">
          <TextField form={form} name="payment_date" label="Payment date" type="date" max={todayIso()} required />
          <SelectField form={form} name="method" label="Method" options={METHODS} required />
        </div>
        <SelectField form={form} name="bank_account" label="Bank account" options={options} required
                     placeholder={banks.isLoading ? "Loading…" : "— choose the bank —"}
                     hint={!banks.isLoading && !options.length
                       ? `No active ${invoice.currency} account in this branch. A Super Admin can add one.`
                       : `Active ${invoice.currency} accounts of this branch.`} />
        <TextField form={form} name="reference" label="Reference" hint="Optional, for example the transfer number." />
        <TextAreaField form={form} name="notes" label="Note" />
      </form>
    </FormDialog>
  );
}
