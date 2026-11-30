import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatDateTime } from "../../utils/format";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import { Spinner } from "../../components/common/Spinner";
import StagesDialog from "./StagesDialog";
import TaskFormModal from "./TaskFormModal";

const boardKey = (projectId) => ["/projects/", projectId, "board"];

const initialsOf = (name) => (name ?? "").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "?";

function TaskCard({ card, stages, canManage, mine, busy, onMove, onOpen, onDragStart }) {
  const draggable = (canManage || mine) && !busy;
  return (
    <article className="kanban-card task-card" draggable={draggable} data-task={card.id}
             onDragStart={(e) => onDragStart(e, card)} aria-label={`${card.title}, ${card.stage_name}`}>
      <button type="button" className="kanban-card-title" onClick={() => onOpen(card)}>{card.title}</button>
      <div className="task-card-meta">
        <span className="avatar xs" title={card.assignee_name ?? "Unassigned"} aria-label={`Assignee: ${card.assignee_name ?? "nobody"}`}>
          {card.assignee_name ? initialsOf(card.assignee_name) : "–"}
        </span>
        <small className={card.is_overdue ? "error-text" : "muted"} data-testid="deadline">
          {card.deadline ? formatDateTime(card.deadline) : formatDate(card.due_date)}{card.is_overdue ? " · overdue" : ""}
        </small>
        <StatusBadge status={card.priority} />
        {card.subtasks_total > 0 && (
          <small className="muted" aria-label={`${card.subtasks_done} of ${card.subtasks_total} subtasks done`}>☑ {card.subtasks_done}/{card.subtasks_total}</small>
        )}
      </div>
      {(canManage || mine) && (
        <select className="input input-sm" aria-label={`Move ${card.title} to stage`} value={card.stage ?? ""} disabled={busy}
                onChange={(e) => onMove(card, e.target.value)}>
          {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      )}
    </article>
  );
}

/** The project's kanban: one column per stage, task cards, native drag and drop plus a stage menu on each card. */
export default function ProjectBoard({ project, onOpenTask }) {
  const { user } = useAuth();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: boardKey(project.id), queryFn: async () => unwrap(await api.get(`/projects/${project.id}/board/`)) });
  const [creatingIn, setCreatingIn] = useState(null);       // a stage
  const [managing, setManaging] = useState(false);
  const [over, setOver] = useState(null);
  const [dragged, setDragged] = useState(null);
  const [confirm, setConfirm] = useState(null);             // { card, stageId, message }
  const refresh = () => ["/projects/", "/tasks/", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const move = useApiAction(async ({ id, stage, confirm_open_subtasks }) =>
    unwrap(await api.post(`/tasks/${id}/move/`, { stage, ...(confirm_open_subtasks ? { confirm_open_subtasks: true } : {}) })),
  { onSuccess: refresh });

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBanner message={parseApiError(q.error).message} onRetry={q.refetch} />;
  const { stages, can_manage: canManage } = q.data;

  async function requestMove(card, stageId, confirmed = false) {
    if (!card || !stageId || String(card.stage) === String(stageId)) return;
    move.reset();
    const r = await move.run({ id: card.id, stage: stageId, confirm_open_subtasks: confirmed });
    if (!r.ok && r.error.fields?.subtasks && canManage) setConfirm({ card, stageId, message: r.error.fields.subtasks });
  }
  const onDragStart = (e, card) => { e.dataTransfer.setData("text/plain", card.id); e.dataTransfer.effectAllowed = "move"; setDragged(card); };
  const onDrop = (e, stage) => { e.preventDefault(); setOver(null); requestMove(dragged, stage.id); setDragged(null); };

  return (
    <section className="card panel-gap" aria-label="Project board">
      <div className="page-header">
        <h3>Board</h3>
        {canManage && <button className="btn btn-ghost" onClick={() => setManaging(true)}>Stages</button>}
      </div>
      <ErrorBanner message={move.error && !confirm ? firstError(move.error) : null} />
      {confirm && (
        <div className="banner warning" role="alertdialog" aria-label="Confirm closing with open subtasks">
          {confirm.message}{" "}
          <button className="btn btn-primary" onClick={async () => { const c = confirm; setConfirm(null); await requestMove(c.card, c.stageId, true); }}>
            Close the task and its subtasks
          </button>{" "}
          <button className="btn btn-ghost" onClick={() => { setConfirm(null); move.reset(); }}>Cancel</button>
        </div>
      )}
      <div className="kanban" aria-busy={move.busy}>
        {stages.map((st) => (
          <section key={st.id} className={`kanban-col ${over === st.id ? "drop-over" : ""}`} aria-label={st.name} data-stage={st.id}
                   onDragOver={(e) => { e.preventDefault(); setOver(st.id); }}
                   onDragLeave={() => setOver((o) => (o === st.id ? null : o))}
                   onDrop={(e) => onDrop(e, st)}>
            <header className="kanban-col-head">
              <span><strong>{st.name}</strong> <b data-testid="stage-count">{st.task_count}</b></span>
              {canManage && (
                <button type="button" className="btn btn-ghost btn-icon" aria-label={`New task in ${st.name}`} onClick={() => setCreatingIn(st)}>
                  <Plus size={16} aria-hidden="true" />
                </button>
              )}
            </header>
            <div className="kanban-cards">
              {st.cards.map((card) => (
                <TaskCard key={card.id} card={card} stages={stages} canManage={canManage} busy={move.busy}
                          mine={String(card.assignee_user) === String(user.id)}
                          onMove={(c, stageId) => requestMove(c, stageId)} onOpen={onOpenTask} onDragStart={onDragStart} />
              ))}
              {!st.cards.length && <p className="muted kanban-empty">{canManage ? "Drop a task here" : "No tasks"}</p>}
            </div>
          </section>
        ))}
      </div>
      {creatingIn && <TaskFormModal projectId={project.id} project={project} stageId={creatingIn.id} onClose={() => setCreatingIn(null)} />}
      {managing && <StagesDialog project={project} stages={stages} onClose={() => setManaging(false)} />}
    </section>
  );
}
