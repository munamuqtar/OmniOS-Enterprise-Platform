import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Trash2 } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatDateTime, toIso, toLocalInput } from "../../utils/format";
import Modal from "../../components/modals/Modal";
import InfoGrid from "../../components/common/InfoGrid";
import ProgressBar from "../../components/common/ProgressBar";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import { Spinner } from "../../components/common/Spinner";
import { LookupField, TextField } from "../../components/forms/fields";

const refreshKeys = ["/tasks/", "/projects/", "dashboard"];

/** Add or edit a subtask: title, assignee (default: the task's), deadline (not after the task's), hours. */
function SubtaskForm({ parent, subtask, branch, onDone, onCancel }) {
  const qc = useQueryClient();
  const form = useFormState({ title: subtask?.title ?? "", assigned_employee: subtask?.assigned_employee ?? parent.assigned_employee ?? "",
                              deadline: toLocalInput(subtask?.deadline), estimated_hours: subtask?.estimated_hours ?? "" });
  const save = useApiAction(async (b) => unwrap(subtask ? await api.put(`/tasks/${subtask.id}/`, b) : await api.post("/tasks/", b)),
                            { onSuccess: () => refreshKeys.forEach((k) => qc.invalidateQueries({ queryKey: [k] })) });
  const max = toLocalInput(parent.deadline);
  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.title.trim()) errors.title = "Enter the subtask title.";
    if (!v.deadline) errors.deadline = "Enter the deadline (date and time).";
    else if (max && v.deadline > max) errors.deadline = `A subtask's deadline cannot be after its task's deadline (${formatDateTime(parent.deadline)}).`;
    if (!(Number(v.estimated_hours) > 0)) errors.estimated_hours = "Estimated hours must be greater than 0.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const body = { title: v.title.trim(), assigned_employee: v.assigned_employee || null, deadline: toIso(v.deadline), estimated_hours: v.estimated_hours };
    const r = await save.run(subtask ? { ...body, project: parent.project } : { ...body, parent: parent.id });
    if (r.ok) onDone(); else form.setErrors(r.error.fields);
  }
  return (
    <form className="inline-form" onSubmit={submit} noValidate aria-label={subtask ? "Edit subtask" : "New subtask"}>
      {save.error && !Object.keys(save.error.fields ?? {}).length && <div className="banner error" role="alert">{firstError(save.error)}</div>}
      <TextField form={form} name="title" label="Subtask" required />
      <LookupField form={form} name="assigned_employee" label="Assignee" endpoint="/employees/"
                   initialLabel={subtask?.assignee_name ?? parent.assignee_name}
                   params={{ branch, work_department: "project", status: "active" }}
                   labelOf={(e) => `${e.first_name} ${e.last_name} (${e.employee_number})`} />
      <div className="form-row">
        <TextField form={form} name="deadline" label="Deadline" type="datetime-local" max={max || undefined} required />
        <TextField form={form} name="estimated_hours" label="Estimated hours" type="number" min="0.25" step="0.25" required />
      </div>
      <div className="page-actions">
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" disabled={save.busy}>{subtask ? "Save subtask" : "Add subtask"}</button>
      </div>
    </form>
  );
}

/** A task with its subtasks: details, time budget, progress, tick boxes; the PM adds, edits and deletes subtasks. */
export default function TaskDetailDialog({ taskId, branch, canManage, onEdit, onClose }) {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(null);               // null | "new" | subtask
  const task = useQuery({ queryKey: ["/tasks/", "detail", taskId], queryFn: async () => unwrap(await api.get(`/tasks/${taskId}/`)) });
  const subs = useQuery({ queryKey: ["/tasks/", "subtasks", taskId],
                          queryFn: async () => unwrap(await api.get("/tasks/", { params: { parent: taskId } })).results });
  const act = useApiAction(async ({ id, verb, done }) => unwrap(verb === "delete"
    ? await api.delete(`/tasks/${id}/`) : await api.post(`/tasks/${id}/done/`, { done })),
  { onSuccess: () => refreshKeys.forEach((k) => qc.invalidateQueries({ queryKey: [k] })) });
  const t = task.data;
  const rows = subs.data ?? [];
  const done = rows.filter((s) => s.status === "completed").length;
  return (
    <Modal title={t ? t.title : "Task"} onClose={onClose}
           footer={<>{canManage && t && !t.parent && <button className="btn btn-ghost" onClick={() => onEdit(t)}>Edit task</button>}
             <button className="btn btn-primary" onClick={onClose}>Close</button></>}>
      {task.isLoading ? <Spinner /> : task.error ? <ErrorBanner message={parseApiError(task.error).message} /> : (
        <>
          <InfoGrid items={[["Stage", t.stage_name ?? (t.parent_title ? `Subtask of ${t.parent_title}` : "—")],
            ["Assignee", t.assignee_name ?? "Unassigned"], ["Planned start", formatDate(t.start_date)],
            ["Deadline", <span key="d" className={t.is_overdue ? "error-text" : ""}>{formatDateTime(t.deadline)}{t.is_overdue ? " · overdue" : ""}</span>],
            ["Time budget", `${Number(t.logged_hours)} h logged of ${Number(t.estimated_hours ?? 0)} h estimated`],
            ["Description", t.description || null]]} />
          {!t.parent && (
            <section className="panel-gap" aria-label="Subtasks">
              <h3>Subtasks <small className="muted" data-testid="subtask-progress">{done}/{rows.length}</small></h3>
              {rows.length > 0 && <ProgressBar value={Math.round((100 * done) / rows.length)} />}
              <ErrorBanner message={act.error && firstError(act.error)} />
              <ul className="subtask-list">
                {rows.map((s) => {
                  const mine = String(s.assignee_user) === String(user.id);
                  return (
                    <li key={s.id} className={s.status === "completed" ? "done" : ""}>
                      <label className="check">
                        <input type="checkbox" checked={s.status === "completed"} disabled={!(canManage || mine) || act.busy}
                               aria-label={`Done: ${s.title}`} onChange={(e) => { act.reset(); act.run({ id: s.id, verb: "done", done: e.target.checked }); }} />
                        <span>{s.title}</span>
                      </label>
                      <small className={s.is_overdue ? "error-text" : "muted"}>{s.assignee_name ?? "Unassigned"} · {formatDateTime(s.deadline)} · {Number(s.estimated_hours ?? 0)} h</small>
                      {canManage && (
                        <span className="page-actions">
                          <button type="button" className="btn btn-ghost btn-icon" aria-label={`Edit ${s.title}`} onClick={() => setEditing(s)}><Pencil size={14} aria-hidden="true" /></button>
                          <button type="button" className="btn btn-ghost btn-icon" aria-label={`Delete ${s.title}`} disabled={act.busy}
                                  onClick={() => { act.reset(); act.run({ id: s.id, verb: "delete" }); }}><Trash2 size={14} aria-hidden="true" /></button>
                        </span>
                      )}
                    </li>
                  );
                })}
                {!rows.length && <li className="muted">No subtasks.</li>}
              </ul>
              {canManage && (editing
                ? <SubtaskForm parent={t} subtask={editing === "new" ? null : editing} branch={branch}
                               onDone={() => setEditing(null)} onCancel={() => setEditing(null)} />
                : <button className="btn btn-ghost" onClick={() => setEditing("new")}>+ Add subtask</button>)}
            </section>
          )}
          {t.status && <p className="muted">Status: <StatusBadge status={t.status} /></p>}
        </>
      )}
    </Modal>
  );
}
