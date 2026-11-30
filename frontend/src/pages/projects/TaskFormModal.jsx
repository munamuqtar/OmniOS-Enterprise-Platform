import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useDetail } from "../../hooks/useDetail";
import { useFormState } from "../../hooks/useFormState";
import { firstError } from "../../utils/errors";
import { formatDate, titleCase, toIso, toLocalInput } from "../../utils/format";
import FormDialog from "../../components/modals/FormDialog";
import { LookupField, SelectField, TextAreaField, TextField } from "../../components/forms/fields";

const PRIORITIES = ["low", "medium", "high", "urgent"].map((v) => ({ value: v, label: titleCase(v) }));

/**
 * The PM creates or edits a task: title, description, stage, assignee (active Project employees of the project's
 * branch), planned start, deadline (date and time, inside the project's planned dates unless confirmed) and hours.
 */
export default function TaskFormModal({ task, projectId, project: projectProp, stageId, onClose }) {
  const qc = useQueryClient();
  const pid = task?.project ?? projectId ?? projectProp?.id;
  const fetched = useDetail("/projects/", projectProp ? null : pid);
  const project = projectProp ?? fetched.data;
  const stages = useQuery({
    queryKey: ["/project-stages/", pid], enabled: Boolean(pid) && !task,
    queryFn: async () => unwrap(await api.get("/project-stages/", { params: { project: pid } })).results,
  });
  const form = useFormState({
    project: pid ?? "", title: task?.title ?? "", description: task?.description ?? "", stage: stageId ?? "",
    assigned_employee: task?.assigned_employee ?? "", start_date: task?.start_date ?? project?.start_date ?? "",
    deadline: toLocalInput(task?.deadline), estimated_hours: task?.estimated_hours ?? "", priority: task?.priority ?? "medium",
    confirm_after_end: false,
  });
  const save = useApiAction(
    async (body) => unwrap(task ? await api.put(`/tasks/${task.id}/`, body) : await api.post("/tasks/", body)),
    { onSuccess: () => ["/tasks/", "/projects/", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })) }
  );
  const v = form.values;
  const deadlineDay = v.deadline ? v.deadline.slice(0, 10) : "";
  const afterEnd = Boolean(project?.end_date && deadlineDay && deadlineDay > project.end_date);

  async function submit(e) {
    e.preventDefault();
    const errors = {};
    if (!v.title.trim()) errors.title = "Enter the task title.";
    if (!v.start_date) errors.start_date = "Enter the planned start.";
    if (!v.deadline) errors.deadline = "Enter the deadline (date and time).";
    else if (v.start_date && deadlineDay < v.start_date) errors.deadline = "The deadline cannot be before the task's planned start.";
    else if (project?.start_date && deadlineDay < project.start_date) errors.deadline = `The deadline cannot be before the project's planned start (${formatDate(project.start_date)}).`;
    else if (afterEnd && !v.confirm_after_end) errors.deadline = `The deadline is after the project's planned end (${formatDate(project.end_date)}). Confirm to keep it.`;
    if (!(Number(v.estimated_hours) > 0)) errors.estimated_hours = "Estimated hours must be greater than 0.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await save.run({ project: v.project, title: v.title.trim(), description: v.description,
      assigned_employee: v.assigned_employee || null, start_date: v.start_date, deadline: toIso(v.deadline),
      estimated_hours: v.estimated_hours, priority: v.priority, ...(v.confirm_after_end ? { confirm_after_end: true } : {}),
      ...(!task && v.stage ? { stage: v.stage } : {}) });
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={task ? "Edit task" : "New task"} formId="task-form" busy={save.busy}
                error={save.error && firstError(save.error)} onClose={onClose} submitLabel="Save task">
      <form id="task-form" onSubmit={submit} noValidate>
        {!pid && (
          <LookupField form={form} name="project" label="Project" endpoint="/projects/" required
                       labelOf={(p) => `${p.project_code} · ${p.name}`} />
        )}
        <TextField form={form} name="title" label="Title" required />
        <TextAreaField form={form} name="description" label="Description" />
        {!task && (
          <SelectField form={form} name="stage" label="Stage" placeholder="To do (default)"
                       options={(stages.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
        )}
        {project && (
          <LookupField form={form} name="assigned_employee" label="Assignee" endpoint="/employees/" initialLabel={task?.assignee_name}
                       params={{ branch: project.branch, work_department: "project", status: "active" }}
                       labelOf={(e) => `${e.first_name} ${e.last_name} (${e.employee_number})`}
                       hint="Active employees of the Project department in this branch. They join the team." />
        )}
        <div className="form-row">
          <TextField form={form} name="start_date" label="Planned start" type="date" min={project?.start_date ?? undefined} required />
          <TextField form={form} name="deadline" label="Deadline" type="datetime-local" required
                     min={project?.start_date ? `${project.start_date}T00:00` : undefined}
                     hint={project?.end_date ? `Project: ${formatDate(project.start_date)} – ${formatDate(project.end_date)}` : undefined} />
        </div>
        {(afterEnd || form.errors.confirm_after_end) && (
          <label className="check">
            <input type="checkbox" checked={v.confirm_after_end} onChange={(e) => form.set("confirm_after_end", e.target.checked)} />
            Keep this deadline after the project's planned end
          </label>
        )}
        <div className="form-row">
          <TextField form={form} name="estimated_hours" label="Estimated hours" type="number" min="0.25" step="0.25" required />
          <SelectField form={form} name="priority" label="Priority" options={PRIORITIES} required />
        </div>
      </form>
    </FormDialog>
  );
}
