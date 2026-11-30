import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { firstError } from "../../utils/errors";
import FormDialog from "../../components/modals/FormDialog";
import { LookupField, TextAreaField, TextField } from "../../components/forms/fields";

/** Plan project: planned start and end (both required, end not before start), optional manager and notes. */
export default function PlanProjectDialog({ project, onClose }) {
  const qc = useQueryClient();
  const form = useFormState({ start_date: project.start_date ?? "", end_date: project.end_date ?? "",
                              manager: project.manager ?? "", notes: project.planning_notes ?? "" });
  const save = useApiAction(async (body) => unwrap(await api.post(`/projects/${project.id}/plan/`, body)), {
    onSuccess: () => ["/projects/", "/tasks/", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });
  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.start_date) errors.start_date = "Enter the planned start date.";
    if (!v.end_date) errors.end_date = "Enter the planned end date.";
    if (v.start_date && v.end_date && v.end_date < v.start_date) errors.end_date = "The planned end cannot be before the planned start.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await save.run({ start_date: v.start_date, end_date: v.end_date, manager: v.manager || null, notes: v.notes });
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={`Plan ${project.name}`} formId="plan-form" busy={save.busy}
                error={save.error && firstError(save.error)} onClose={onClose} submitLabel="Save plan">
      <form id="plan-form" onSubmit={submit} noValidate>
        <div className="form-row">
          <TextField form={form} name="start_date" label="Planned start" type="date" required />
          <TextField form={form} name="end_date" label="Planned end" type="date" min={form.values.start_date} required />
        </div>
        <LookupField form={form} name="manager" label="Project manager" endpoint="/lookups/users/"
                     params={{ role: "project_manager", branch: project.branch }} initialLabel={project.manager_name}
                     hint="Leave empty to manage it yourself." />
        <TextAreaField form={form} name="notes" label="Notes" />
        <p className="muted">Saving creates the board with the stages To do, In progress, Review and Done.</p>
      </form>
    </FormDialog>
  );
}
