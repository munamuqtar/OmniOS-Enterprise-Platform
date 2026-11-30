import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useAuth } from "../../app/providers/auth-context";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useDetail } from "../../hooks/useDetail";
import { useFormState } from "../../hooks/useFormState";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatDateTime, formatNumber } from "../../utils/format";
import { OPP_STAGES, OPP_STAGE_LABEL, validateOpportunity } from "../../utils/workflow";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import { Spinner } from "../../components/common/Spinner";
import ConfirmDialog from "../../components/modals/ConfirmDialog";
import FormDialog from "../../components/modals/FormDialog";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";
import DataTable from "../../components/tables/DataTable";
import ListSummary, { ListTotals } from "../../components/tables/ListSummary";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { LookupField, SelectField, TextAreaField, TextField } from "../../components/forms/fields";
import ActivitiesPanel from "./ActivitiesPanel";
import StarRating from "../../components/forms/StarRating";
import ActivityIcon from "./ActivityIcon";

const BOARD_KEY = ["/opportunities/", "board"];
const STAR_FILTERS = [1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: `${n}+ star${n > 1 ? "s" : ""}` }));
const SORTS = [{ value: "stars", label: "Stars, high first" }, { value: "revenue", label: "Expected revenue" }];

/** Saves a rating at once (PATCH), shows it immediately, and puts it back if the server refuses. */
function useRating(opp) {
  const qc = useQueryClient();
  const [rating, setRating] = useState(opp?.priority ?? 0);
  const save = useApiAction(async (priority) => unwrap(await api.patch(`/opportunities/${opp.id}/`, { priority })),
                            { onSuccess: () => qc.invalidateQueries({ queryKey: ["/opportunities/"] }) });
  const change = async (n) => {
    const before = rating;
    setRating(n);
    if (!opp?.id) return;
    const r = await save.run(n);
    if (!r.ok) setRating(before);
  };
  return { rating, change, error: save.error };
}

function OpportunityForm({ opp, onClose }) {
  const qc = useQueryClient();
  const { hasRole } = useAuth();
  const branches = useBranchOptions();
  const form = useFormState({
    name: opp?.name ?? "", contact_name: opp?.contact_name ?? "", contact_email: opp?.contact_email ?? "",
    contact_phone: opp?.contact_phone ?? "", expected_revenue: opp?.expected_revenue ?? "",
    branch: opp?.branch ?? (branches.length === 1 ? branches[0].id : ""), owner: opp?.owner ?? "",
    notes: opp?.notes ?? "",
  });
  const history = useDetail("/opportunities/", opp?.id, "history/");
  const stars = useRating(opp);
  const save = useApiAction(
    async (body) => unwrap(opp ? await api.put(`/opportunities/${opp.id}/`, body) : await api.post("/opportunities/", body)),
    { onSuccess: () => qc.invalidateQueries({ queryKey: ["/opportunities/"] }) }
  );
  async function submit(e) {
    e.preventDefault();
    const errors = validateOpportunity(form.values);
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const v = form.values;
    const r = await save.run({ ...v, owner: v.owner || null, branch: v.branch || undefined,
                               ...(opp ? {} : { priority: stars.rating }) });
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={opp ? `Opportunity: ${opp.name}` : "New opportunity"} formId="opp-form" busy={save.busy}
                error={save.error?.message} onClose={onClose} submitLabel="Save">
      <form id="opp-form" onSubmit={submit} noValidate>
        <TextField form={form} name="name" label="Opportunity name" required />
        <div className="field">
          <span>Rating</span>
          <StarRating value={stars.rating} onChange={stars.change} label="Rating" size={20} />
          {stars.error && <small className="error-text" role="alert">{firstError(stars.error)}</small>}
        </div>
        <div className="form-row">
          <TextField form={form} name="contact_name" label="Contact name" required />
          <TextField form={form} name="contact_phone" label="Contact phone" type="tel" required />
        </div>
        <TextField form={form} name="contact_email" label="Contact email" type="email" required />
        <TextField form={form} name="expected_revenue" label="Expected revenue" type="number" min="0.01" step="0.01" required />
        {branches.length > 1 && (
          <SelectField form={form} name="branch" label="Branch" required
                       options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
        {hasRole("sales_manager") ? (
          <LookupField form={form} name="owner" label="Owner" endpoint="/lookups/users/" params={{ role: "sales" }}
                       initialLabel={opp?.owner_name} hint="People who work in Sales. Leave empty to own it yourself." />
        ) : opp?.owner_name && <p className="muted">Owner: {opp.owner_name}</p>}
        <TextAreaField form={form} name="notes" label="Notes" />
      </form>
      {opp && <ActivitiesPanel opportunity={opp} />}
      {opp && (
        <section className="panel-gap">
          <h3>Stage history</h3>
          {history.isLoading ? <Spinner /> : (
            <ul className="activity">
              {(history.data ?? []).map((h, i) => (
                <li key={i}>
                  <StatusBadge status={h.from_stage} /> → <StatusBadge status={h.to_stage} /> by <strong>{h.changed_by_name ?? "system"}</strong>
                  {h.reason && <em> {h.reason}</em>}
                  <small className="muted">{formatDateTime(h.created_at)}</small>
                </li>
              ))}
              {!history.data?.length && <li className="muted">Still in its first stage.</li>}
            </ul>
          )}
        </section>
      )}
    </FormDialog>
  );
}

function NextActivity({ activity: a }) {
  const when = a.due_date ? formatDate(a.due_date) : "no date";
  return (
    <small className={`next-activity ${a.overdue ? "overdue" : ""}`} title={a.summary}
           aria-label={`Next activity: ${a.summary}, ${a.due_date ? `due ${when}` : "no due date"}${a.overdue ? ", overdue" : ""}`}>
      <ActivityIcon type={a.type} size={13} /> {when}
    </small>
  );
}

function Card({ card, onMove, onOpen, onDragStart, busy }) {
  const stars = useRating(card);
  return (
    <article className="kanban-card" draggable={!busy} onDragStart={(e) => onDragStart(e, card)}
             aria-label={`${card.name}, ${card.contact_name}, ${formatNumber(card.expected_revenue)}`}>
      <button type="button" className="kanban-card-title" onClick={() => onOpen(card)}>{card.name}</button>
      <span className="muted">{card.contact_name}</span>
      <StarRating value={stars.rating} onChange={stars.change} label={`Rating of ${card.name}`} size={14} />
      {stars.error && <small className="error-text" role="alert">{firstError(stars.error)}</small>}
      <div className="kanban-card-foot">
        <strong>{formatNumber(card.expected_revenue)}</strong>
        <select className="input input-sm" aria-label={`Move ${card.name} to stage`} value={card.stage} disabled={busy}
                onChange={(e) => onMove(card, e.target.value)}>
          {OPP_STAGES.map((s) => <option key={s} value={s}>{OPP_STAGE_LABEL[s]}</option>)}
          <option value="lost">Mark lost…</option>
        </select>
      </div>
      {card.next_activity && <NextActivity activity={card.next_activity} />}
      {card.quote_count > 0 && <small className="muted">{card.quote_count} quotation(s)</small>}
    </article>
  );
}

function OpportunityBoard() {
  const qc = useQueryClient();
  const { hasRole } = useAuth();
  const branches = useBranchOptions();
  const [search, setSearch] = useState("");
  const [branch, setBranch] = useState("");
  const [minStars, setMinStars] = useState("");
  const [sort, setSort] = useState("");
  const [editing, setEditing] = useState(null);          // null | "new" | opportunity
  const [losing, setLosing] = useState(null);
  const [over, setOver] = useState(null);
  const [dragged, setDragged] = useState(null);
  const params = { ...(search.trim() ? { search: search.trim() } : {}), ...(branch ? { branch } : {}),
                   ...(minStars ? { min_priority: minStars } : {}), ...(sort ? { sort } : {}) };

  const board = useQuery({
    queryKey: [...BOARD_KEY, params],
    queryFn: async () => unwrap(await api.get("/opportunities/board/", { params })),
  });
  const move = useApiAction(
    async ({ id, stage, reason = "" }) => unwrap(await api.post(`/opportunities/${id}/stage/`, { stage, reason })),
    { onSuccess: () => { qc.invalidateQueries({ queryKey: ["/opportunities/"] }); qc.invalidateQueries({ queryKey: ["/clients/"] }); } }
  );

  const requestMove = (card, stage) => {
    if (!card || stage === card.stage) return;
    move.reset();
    if (stage === "lost") setLosing(card); else move.run({ id: card.id, stage });
  };
  const onDragStart = (e, card) => {
    e.dataTransfer.setData("text/plain", card.id);
    e.dataTransfer.effectAllowed = "move";
    setDragged(card);
  };
  const onDrop = (e, stage) => {
    e.preventDefault();
    setOver(null);
    requestMove(dragged, stage);
    setDragged(null);
  };

  return (
    <>
      <PageHeader title="Opportunities" subtitle="Drag a card to another column, or use its stage menu, to move it through the pipeline."
                  actions={<><ViewToggle />{hasRole("sales") && <button className="btn btn-primary" onClick={() => setEditing("new")}>New opportunity</button>}</>} />
      <div className="filters">
        <SearchBox value={search} onChange={setSearch} placeholder="Search name or contact…" />
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={branch} onChange={setBranch}
                        options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
        <FilterSelect label="Stars" allLabel="Any rating" value={minStars} onChange={setMinStars} options={STAR_FILTERS} />
        <FilterSelect label="Sort" allLabel="Newest first" value={sort} onChange={setSort} options={SORTS} />
        {board.data?.lost_count > 0 && <span className="muted">{board.data.lost_count} lost</span>}
      </div>
      <ErrorBanner message={firstError(move.error)} />
      {board.isLoading ? <Spinner /> : board.error ? (
        <ErrorBanner message={parseApiError(board.error).message} onRetry={board.refetch} />
      ) : (
        <div className="kanban" aria-busy={move.busy}>
          {board.data.columns.map((col) => (
            <section key={col.stage} className={`kanban-col ${over === col.stage ? "drop-over" : ""}`} aria-label={col.label}
                     onDragOver={(e) => { e.preventDefault(); setOver(col.stage); }}
                     onDragLeave={() => setOver((o) => (o === col.stage ? null : o))}
                     onDrop={(e) => onDrop(e, col.stage)}>
              <header className="kanban-col-head">
                <span><StatusBadge status={col.stage} /> <b>{col.count}</b></span>
                <small className="muted">{formatNumber(col.expected_revenue)}</small>
              </header>
              <div className="kanban-cards">
                {col.cards.map((card) => (
                  <Card key={`${card.id}-${card.priority}`} card={card} busy={move.busy} onMove={requestMove}
                        onOpen={setEditing} onDragStart={onDragStart} />
                ))}
                {!col.cards.length && <p className="muted kanban-empty">Drop a card here</p>}
              </div>
            </section>
          ))}
        </div>
      )}
      {editing && <OpportunityForm opp={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog open={!!losing} title={`Mark "${losing?.name}" as lost`} danger requireReason confirmLabel="Mark lost"
                     message="Lost opportunities leave the board. Say why, so the team can learn from it."
                     busy={move.busy} error={firstError(move.error)} onCancel={() => setLosing(null)}
                     onConfirm={async (reason) => {
                       const r = await move.run({ id: losing.id, stage: "lost", reason });
                       if (r.ok) setLosing(null);
                     }} />
    </>
  );
}

function ViewToggle() {
  const [params] = useSearchParams();
  const list = params.get("view") === "list";
  return (
    <div className="tabs seg" role="tablist" aria-label="View">
      <Link role="tab" aria-selected={!list} className={`tab ${list ? "" : "active"}`} to="?">Board</Link>
      <Link role="tab" aria-selected={list} className={`tab ${list ? "active" : ""}`} to="?view=list">List</Link>
    </div>
  );
}

/** Every opportunity, any stage, as a filterable list. Dashboard cards link here (?view=list&stage=…). */
function OpportunityList() {
  const list = usePaginatedList("/opportunities/", {}, { urlState: true });
  const branches = useBranchOptions();
  const [editing, setEditing] = useState(null);
  const columns = [
    { key: "name", header: "Opportunity" },
    { key: "client_name", header: "Customer", render: (r) => r.client_name ?? r.lead_name ?? r.contact_name },
    { key: "owner_name", header: "Salesperson", render: (r) => r.owner_name ?? "—" },
    { key: "branch_name", header: "Branch" },
    { key: "expected_revenue", header: "Expected revenue", render: (r) => formatNumber(r.expected_revenue) },
    { key: "stage", header: "Stage", render: (r) => <StatusBadge status={r.stage} /> },
    { key: "created_at", header: "Created", render: (r) => formatDate(r.created_at) },
  ];
  return (
    <>
      <PageHeader title="Opportunities" subtitle="Every opportunity in your branches, in any stage." actions={<ViewToggle />} />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search name or contact…" />
        <FilterSelect label="Stage" allLabel="All stages" value={list.filters.stage ?? ""} onChange={(v) => list.setFilter("stage", v)}
                      options={Object.entries(OPP_STAGE_LABEL).map(([value, label]) => ({ value, label }))} />
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""} onChange={(v) => list.setFilter("branch", v)}
                        options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
      </div>
      <ListSummary list={list} noun="opportunities" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch} onRowClick={setEditing}
                 emptyTitle="No opportunities found"
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      <ListTotals totals={list.totals} labels={{ expected_revenue: "Expected revenue" }} />
      {editing && <OpportunityForm opp={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

export default function OpportunitiesPage() {
  const [params] = useSearchParams();
  return params.get("view") === "list" ? <OpportunityList /> : <OpportunityBoard />;
}
