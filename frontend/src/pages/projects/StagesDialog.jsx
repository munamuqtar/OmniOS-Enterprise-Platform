import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { firstError } from "../../utils/errors";
import Modal from "../../components/modals/Modal";

/** The PM adds, renames, reorders and deletes the project's stages. */
export default function StagesDialog({ project, stages, onClose }) {
  const qc = useQueryClient();
  const [names, setNames] = useState(Object.fromEntries(stages.map((s) => [s.id, s.name])));
  const [newName, setNewName] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["/projects/"] });
  const act = useApiAction(async ({ verb, id, body }) => {
    if (verb === "add") return unwrap(await api.post("/project-stages/", { project: project.id, name: body }));
    if (verb === "rename") return unwrap(await api.patch(`/project-stages/${id}/`, { name: body }));
    if (verb === "delete") return unwrap(await api.delete(`/project-stages/${id}/`));
    return unwrap(await api.post("/project-stages/reorder/", { project: project.id, order: body }));
  }, { onSuccess: refresh });
  const run = (args) => { act.reset(); return act.run(args); };
  const swap = (i, j) => {
    const order = stages.map((s) => s.id);
    [order[i], order[j]] = [order[j], order[i]];
    return run({ verb: "reorder", body: order });
  };
  return (
    <Modal title="Stages" onClose={onClose} footer={<button className="btn btn-primary" onClick={onClose}>Done</button>}>
      {act.error && <div className="banner error" role="alert">{firstError(act.error)}</div>}
      <ul className="stage-list">
        {stages.map((s, i) => (
          <li key={s.id}>
            <input className="input" aria-label={`Name of stage ${i + 1}`} value={names[s.id] ?? ""}
                   onChange={(e) => setNames((n) => ({ ...n, [s.id]: e.target.value }))}
                   onBlur={() => names[s.id] !== s.name && run({ verb: "rename", id: s.id, body: names[s.id] })} />
            <small className="muted">{s.task_count} task(s){s.status ? " · status stage" : ""}</small>
            <button type="button" className="btn btn-ghost btn-icon" aria-label={`Move ${s.name} left`} disabled={i === 0 || act.busy} onClick={() => swap(i, i - 1)}><ArrowUp size={14} aria-hidden="true" /></button>
            <button type="button" className="btn btn-ghost btn-icon" aria-label={`Move ${s.name} right`} disabled={i === stages.length - 1 || act.busy} onClick={() => swap(i, i + 1)}><ArrowDown size={14} aria-hidden="true" /></button>
            <button type="button" className="btn btn-ghost btn-icon" aria-label={`Delete ${s.name}`} disabled={act.busy} onClick={() => run({ verb: "delete", id: s.id })}><Trash2 size={14} aria-hidden="true" /></button>
          </li>
        ))}
      </ul>
      <form className="inline" onSubmit={async (e) => { e.preventDefault(); const r = await run({ verb: "add", body: newName }); if (r.ok) setNewName(""); }}>
        <input className="input" aria-label="New stage name" placeholder="New stage, for example Testing" value={newName} onChange={(e) => setNewName(e.target.value)} />
        <button className="btn btn-primary" disabled={act.busy || !newName.trim()}>Add stage</button>
      </form>
    </Modal>
  );
}
