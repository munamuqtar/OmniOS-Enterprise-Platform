import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { firstError } from "../../utils/errors";
import { MULTIPART, toFormData } from "../../utils/forms";
import { todayIso } from "../../utils/format";
import { EXPENSE_CATEGORIES, RECEIPT_ACCEPT, RECEIPT_MAX_MB } from "../../utils/hr";
import FormDialog from "../../components/modals/FormDialog";
import { FileField, LookupField, SelectField, TextField } from "../../components/forms/fields";

export default function ExpenseForm({ expense, onClose }) {
  const qc = useQueryClient();
  const form = useFormState({
    date: expense?.date ?? todayIso(), category: expense?.category ?? "transport", amount: expense?.amount ?? "",
    currency: expense?.currency ?? "USD", description: expense?.description ?? "", project: expense?.project ?? "",
    receipt: null,
  });
  const save = useApiAction(async (values) => {
    const body = toFormData({ ...values, receipt: values.receipt ?? undefined });
    return unwrap(expense ? await api.put(`/expenses/${expense.id}/`, body, MULTIPART) : await api.post("/expenses/", body, MULTIPART));
  }, { onSuccess: () => qc.invalidateQueries({ queryKey: ["/expenses/"] }) });
  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    if (!(Number(v.amount) > 0)) { form.setErrors({ amount: "Amount must be greater than zero." }); return; }
    if (v.date > todayIso()) { form.setErrors({ date: "The expense date cannot be in the future." }); return; }
    const r = await save.run(v);
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={expense ? "Edit expense" : "New expense"} formId="expense-form" busy={save.busy}
                error={save.error && firstError(save.error)} onClose={onClose} submitLabel="Save as draft">
      <form id="expense-form" onSubmit={submit}>
        <div className="form-row">
          <TextField form={form} name="date" label="Date" type="date" max={todayIso()} required />
          <SelectField form={form} name="category" label="Category" required options={EXPENSE_CATEGORIES} />
        </div>
        <div className="form-row">
          <TextField form={form} name="amount" label="Amount" type="number" min="0.01" step="0.01" required />
          <TextField form={form} name="currency" label="Currency" maxLength={3} required />
        </div>
        <TextField form={form} name="description" label="Description" required />
        <LookupField form={form} name="project" label="Project (optional)" endpoint="/projects/" params={{ status: "active" }}
                     labelOf={(p) => `${p.project_code} · ${p.name}`} initialLabel={expense?.project_name}
                     hint="Project expenses are approved by the project manager; others by HR." />
        <FileField form={form} name="receipt" label={expense?.has_receipt ? "Replace receipt" : "Receipt (optional)"}
                   accept={RECEIPT_ACCEPT} maxMb={RECEIPT_MAX_MB} hint={`PDF or image, up to ${RECEIPT_MAX_MB} MB.`} />
      </form>
    </FormDialog>
  );
}
