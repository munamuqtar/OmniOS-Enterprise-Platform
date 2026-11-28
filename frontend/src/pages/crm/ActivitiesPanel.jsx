import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Trash2 } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { firstError } from "../../utils/errors";
import { formatDate, formatDateTime, todayIso } from "../../utils/format";
import { Spinner } from "../../components/common/Spinner";
import { LookupField, SelectField, TextField } from "../../components/forms/fields";
import { ACTIVITY_TYPES } from "./activityTypes";
import ActivityIcon from "./ActivityIcon";

/** Activities of one opportunity: schedule, mark done, delete (planned only). */
export default function ActivitiesPanel({ opportunity }) {
  const qc = useQueryClient();
  const key = ["/activities/", "opportunity", opportunity.id];
  const list = useQuery({
    queryKey: key,
    queryFn: async () => unwrap(await api.get("/activities/", { params: { opportunity: opportunity.id } })).results,
  });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["/activities/"] }); qc.invalidateQueries({ queryKey: ["/opportunities/"] }); };
  const form = useFormState({ type: "call", summary: "", due_date: todayIso(1), assigned_to: "" });
  const schedule = useApiAction(async (body) => unwrap(await api.post("/activities/", body)), { onSuccess: refresh });
  const act = useApiAction(async ({ id, verb }) => unwrap(verb === "delete"
    ? await api.delete(`/activities/${id}/`) : await api.post(`/activities/${id}/done/`)), { onSuccess: refresh });

  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.summary.trim()) errors.summary = "Describe the activity.";
    if (v.due_date && v.due_date < todayIso()) errors.due_date = "The due date cannot be in the past.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await schedule.run({ ...v, opportunity: opportunity.id, due_date: v.due_date || null, assigned_to: v.assigned_to || null });
    if (r.ok) form.reset({ type: "call", summary: "", due_date: todayIso(1), assigned_to: "" });
    else form.setErrors(r.error.fields);
  }

  const closed = opportunity.stage === "lost";
  return (
    <section className="panel-gap" aria-label="Activities">
      <h3>Activities</h3>
      {(schedule.error || act.error) && <div className="banner error" role="alert">{firstError(schedule.error || act.error)}</div>}
      {list.isLoading ? <Spinner /> : (
        <ul className="activity-list">
          {(list.data ?? []).map((a) => {
            return (
              <li key={a.id} className={`activity-item ${a.status} ${a.overdue ? "overdue" : ""}`}>
                <ActivityIcon type={a.type} />
                <div>
                  <strong>{a.summary}</strong>
                  <small className="muted block">
                    {a.type_label}{a.due_date ? ` · due ${formatDate(a.due_date)}` : ""}{a.overdue ? " (overdue)" : ""}
                    {a.assigned_to_name ? ` · ${a.assigned_to_name}` : ""}
                    {a.status === "done" ? ` · done ${formatDateTime(a.done_at)}` : ""}
                  </small>
                </div>
                {a.status === "planned" && (
                  <span className="page-actions">
                    <button type="button" className="btn btn-ghost" disabled={act.busy} aria-label={`Mark "${a.summary}" done`}
                            onClick={() => act.run({ id: a.id, verb: "done" })}><Check size={16} aria-hidden="true" /> Done</button>
                    <button type="button" className="btn btn-ghost" disabled={act.busy} aria-label={`Delete "${a.summary}"`}
                            onClick={() => act.run({ id: a.id, verb: "delete" })}><Trash2 size={16} aria-hidden="true" /></button>
                  </span>
                )}
              </li>
            );
          })}
          {!list.data?.length && <li className="muted">No activities yet.</li>}
        </ul>
      )}
      {!closed && (
        <form onSubmit={submit} noValidate aria-label="Schedule an activity">
          <div className="form-row">
            <SelectField form={form} name="type" label="Type" required options={ACTIVITY_TYPES} />
            <TextField form={form} name="due_date" label="Due date" type="date" min={todayIso()} />
          </div>
          <TextField form={form} name="summary" label="Summary" required />
          <LookupField form={form} name="assigned_to" label="Assigned to" endpoint="/lookups/users/"
                       params={{ role: "sales", branch: opportunity.branch }} hint="Leave empty to assign it to yourself." />
          <button className="btn btn-primary" disabled={schedule.busy}>{schedule.busy ? "Scheduling…" : "Schedule activity"}</button>
        </form>
      )}
    </section>
  );
}
