import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Clock, Plus, Trash2 } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { firstError } from "../../utils/errors";
import { formatDateTime, nowLocalInput, toIso } from "../../utils/format";
import { SelectField, TextField } from "../../components/forms/fields";
import { Spinner } from "../../components/common/Spinner";
import { ACTIVITY_TYPES, describeActivity } from "./activityTypes";
import ActivityIcon from "./ActivityIcon";

const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea, [href], [tabindex]:not([tabindex="-1"])';

/**
 * The activity icon on a kanban card or list row: a clock when nothing is planned, otherwise the icon of the
 * next planned activity (red when overdue). It opens the activity popover. Pressing it never starts dragging
 * the card (the card asks isPressed() in its dragstart) and clicking it never opens the card or the row.
 */
export function ActivityTrigger({ opportunity, pressRef }) {
  const [open, setOpen] = useState(false);
  const button = useRef(null);
  const next = opportunity.next_activity;
  const label = next ? `Next activity. ${describeActivity(next)}. Open activities` : `Schedule an activity for ${opportunity.name}`;
  // The press lasts until the button is released anywhere (or a drag ends), not until the pointer leaves the icon:
  // a real drag leaves the 28px icon before the browser fires dragstart on the card.
  const press = () => {
    if (!pressRef) return;
    pressRef.current = true;
    const release = () => {
      pressRef.current = false;
      window.removeEventListener("pointerup", release, true);
      window.removeEventListener("dragend", release, true);
    };
    window.addEventListener("pointerup", release, true);
    window.addEventListener("dragend", release, true);
  };
  return (
    <>
      <button ref={button} type="button" className={`activity-trigger ${next ? "has-next" : ""} ${next?.overdue ? "overdue" : ""}`}
              draggable={false} aria-haspopup="dialog" aria-expanded={open} aria-label={label}
              title={next ? describeActivity(next) : "Schedule an activity"} data-activity-trigger={opportunity.id}
              onPointerDown={(e) => { e.stopPropagation(); press(); }}
              onMouseDown={(e) => e.stopPropagation()}
              onDragStart={(e) => { e.preventDefault(); e.stopPropagation(); }}
              onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}>
        {next ? <ActivityIcon type={next.type} size={15} /> : <Clock size={15} aria-hidden="true" />}
      </button>
      {open && <ActivityPopover opportunity={opportunity} anchor={button}
                                onClose={() => { setOpen(false); button.current?.focus(); }} />}
    </>
  );
}

/** Next to the icon: below it, or above when there is more room there; never outside the window. The popover
 *  is measured again whenever its size changes (the form opens, the list loads), and scrolls inside if needed. */
function usePosition(anchor, popover) {
  const [pos, setPos] = useState({ top: 0, left: 0, maxHeight: undefined });
  useLayoutEffect(() => {
    const place = () => {
      const a = anchor.current?.getBoundingClientRect();
      if (!a) return;
      const el = popover.current;
      const width = el?.offsetWidth || 340;
      const height = el?.scrollHeight || 0;
      const left = Math.max(8, Math.min(a.left, window.innerWidth - width - 8));
      const roomBelow = window.innerHeight - a.bottom - 14;
      const roomAbove = a.top - 14;
      const below = height <= roomBelow || roomBelow >= roomAbove;
      const maxHeight = Math.max(160, below ? roomBelow : roomAbove);
      const top = below ? a.bottom + 6 : Math.max(8, a.top - 6 - Math.min(height, maxHeight));
      setPos((p) => (p.top === top && p.left === left && p.maxHeight === maxHeight ? p : { top, left, maxHeight }));
    };
    place();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    if (observer && popover.current) {
      observer.observe(popover.current);
      [...popover.current.children].forEach((c) => observer.observe(c));
    }
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  });
  return pos;
}

/** Planned activities of one opportunity, with Mark done, Delete and "Schedule an activity". */
export function ActivityPopover({ opportunity, anchor, onClose }) {
  const ref = useRef(null);
  const pos = usePosition(anchor, ref);
  const qc = useQueryClient();
  const [scheduling, setScheduling] = useState(false);
  const key = ["/activities/", "opportunity", opportunity.id, "planned"];
  const list = useQuery({
    queryKey: key,
    queryFn: async () => unwrap(await api.get("/activities/", { params: { opportunity: opportunity.id, status: "planned" } })).results,
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["/opportunities/"] });      // the board and the list: the card icon changes
    qc.invalidateQueries({ queryKey: ["/activities/"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const act = useApiAction(async ({ id, verb }) => unwrap(verb === "delete"
    ? await api.delete(`/activities/${id}/`) : await api.post(`/activities/${id}/done/`)), { onSuccess: refresh });

  // Escape and clicks outside close it; Tab stays inside while it is open.
  useEffect(() => {
    const onDown = (e) => {
      if (!ref.current?.contains(e.target) && !anchor.current?.contains(e.target)) onClose();
    };
    const onKey = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); return; }
      if (e.key !== "Tab" || !ref.current) return;
      const items = [...ref.current.querySelectorAll(FOCUSABLE)];
      if (!items.length) return;
      const [first, last] = [items[0], items[items.length - 1]];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey, true);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey, true); };
  }, [anchor, onClose]);
  useEffect(() => { ref.current?.querySelector(FOCUSABLE)?.focus(); }, [scheduling]);

  const closed = opportunity.stage === "lost";
  return createPortal(
    // Events stay in the popover: React would otherwise bubble them to the card or table row behind it.
    <div ref={ref} className="activity-popover" role="dialog" aria-label={`Activities: ${opportunity.name}`}
         style={{ top: pos.top, left: pos.left, maxHeight: pos.maxHeight }}
         onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}
         onPointerDown={(e) => e.stopPropagation()} onDragStart={(e) => e.stopPropagation()}>
      <header><strong>Planned activities</strong><span className="muted"> · {opportunity.name}</span></header>
      {act.error && <div className="banner error" role="alert">{firstError(act.error)}</div>}
      {list.isLoading ? <Spinner /> : (
        <ul className="activity-list">
          {(list.data ?? []).map((a) => (
            <li key={a.id} className={`activity-item ${a.overdue ? "overdue" : ""}`}>
              <ActivityIcon type={a.type} />
              <div>
                <strong>{a.summary}</strong>
                <small className={`block ${a.overdue ? "error-text" : "muted"}`}>
                  {a.type_label} · {a.due_at ? formatDateTime(a.due_at) : "no due date"}{a.overdue ? " · overdue" : ""}
                  {a.assigned_to_name ? ` · ${a.assigned_to_name}` : ""}
                </small>
              </div>
              <span className="page-actions">
                <button type="button" className="btn btn-ghost btn-sm" disabled={act.busy} aria-label={`Mark "${a.summary}" done`}
                        onClick={() => act.run({ id: a.id, verb: "done" })}><Check size={14} aria-hidden="true" /> Mark done</button>
                <button type="button" className="btn btn-ghost btn-sm" disabled={act.busy} aria-label={`Delete "${a.summary}"`}
                        onClick={() => act.run({ id: a.id, verb: "delete" })}><Trash2 size={14} aria-hidden="true" /></button>
              </span>
            </li>
          ))}
          {!list.data?.length && <li className="muted">Nothing planned.</li>}
        </ul>
      )}
      {closed ? <p className="muted">Lost opportunities take no new activities.</p>
        : scheduling ? <ScheduleForm opportunity={opportunity} onDone={() => { setScheduling(false); refresh(); }}
                                     onCancel={() => setScheduling(false)} />
          : (
            <button type="button" className="btn btn-ghost" onClick={() => setScheduling(true)}>
              <Plus size={14} aria-hidden="true" /> Schedule an activity
            </button>
          )}
    </div>,
    document.body
  );
}

function ScheduleForm({ opportunity, onDone, onCancel }) {
  const { user } = useAuth();
  const people = useQuery({
    queryKey: ["/lookups/users/", "sales", opportunity.branch],
    queryFn: async () => {
      const body = unwrap(await api.get("/lookups/users/", { params: { role: "sales", branch: opportunity.branch } }));
      return body.results ?? body;
    },
    staleTime: 60000,
  });
  const options = (people.data ?? []).map((p) => ({ value: p.id, label: p.name }));
  const form = useFormState({ type: "call", summary: "", due_at: "", assigned_to: "" });
  const assignee = form.values.assigned_to || (options.some((o) => o.value === user?.id) ? user.id : "");
  const save = useApiAction(async (body) => unwrap(await api.post("/activities/", body)));

  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.summary.trim()) errors.summary = "Describe the activity.";
    if (!v.due_at) errors.due_at = "Pick the due date and time.";
    else if (new Date(v.due_at) < new Date()) errors.due_at = "The due date and time cannot be in the past.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const r = await save.run({ opportunity: opportunity.id, type: v.type, summary: v.summary.trim(),
                               due_at: toIso(v.due_at), assigned_to: assignee || null });
    if (r.ok) onDone(); else form.setErrors(r.error.fields);
  }
  return (
    <form className="activity-form" onSubmit={submit} noValidate aria-label="Schedule an activity">
      {save.error && !Object.keys(save.error.fields ?? {}).length && <div className="banner error" role="alert">{firstError(save.error)}</div>}
      <SelectField form={form} name="type" label="Activity type" required options={ACTIVITY_TYPES} />
      <TextField form={form} name="summary" label="Summary" required maxLength={255} />
      <TextField form={form} name="due_at" label="Due date and time" type="datetime-local" required min={nowLocalInput()} />
      <SelectField form={{ ...form, values: { ...form.values, assigned_to: assignee } }} name="assigned_to" label="Assigned to"
                   options={options} hint={people.isLoading ? "Loading Sales users…" : "Sales users of this branch."} />
      <div className="page-actions">
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" disabled={save.busy}>{save.busy ? "Saving…" : "Save"}</button>
      </div>
    </form>
  );
}
