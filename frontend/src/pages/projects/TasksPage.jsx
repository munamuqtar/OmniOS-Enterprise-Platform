import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../app/providers/auth-context";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { parseApiError } from "../../utils/errors";
import { formatDate, formatDateTime, titleCase } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ListSummary from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";
import TaskFormModal from "./TaskFormModal";
import TaskDetailDialog from "./TaskDetailDialog";
import TaskStatusButtons from "./TaskStatusButtons";

const opts = (list) => list.map((v) => ({ value: v, label: titleCase(v) }));

export default function TasksPage() {
  const { hasRole } = useAuth();
  const canManage = hasRole("project_manager");
  const list = usePaginatedList("/tasks/", {}, { urlState: true });
  const [editing, setEditing] = useState(null);       // null | "new" | task
  const [opened, setOpened] = useState(null);         // a row: its task (a subtask opens its parent)

  const columns = [
    { key: "title", header: "Task", render: (r) => (r.parent_title
      ? <span><small className="muted">↳ {r.parent_title} ·</small> {r.title}</span>
      : <>{r.title}{r.subtasks_total > 0 && <small className="muted"> ☑ {r.subtasks_done}/{r.subtasks_total}</small>}</>) },
    { key: "project_name", header: "Project", render: (r) => <Link to={`/projects/${r.project}`} onClick={(e) => e.stopPropagation()}>{r.project_name}</Link> },
    { key: "assignee_name", header: "Assignee" },
    { key: "stage_name", header: "Stage", render: (r) => r.stage_name ?? "—" },
    { key: "start_date", header: "Planned start", render: (r) => formatDate(r.start_date) },
    { key: "deadline", header: "Deadline", render: (r) => <>{formatDateTime(r.deadline ?? r.due_date)} {r.is_overdue && <span className="badge red">Overdue</span>}</> },
    { key: "estimated_hours", header: "Hours", render: (r) => (r.estimated_hours ? `${Number(r.logged_hours ?? 0)} / ${Number(r.estimated_hours)}` : "—") },
    { key: "priority", header: "Priority", render: (r) => <StatusBadge status={r.priority} /> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "actions", header: "", render: (r) => <TaskStatusButtons task={r} /> },
  ];

  return (
    <>
      <PageHeader title="Tasks" subtitle={canManage ? "Everything assigned across your projects" : "Work assigned to you"}
                  actions={canManage && <button className="btn btn-primary" onClick={() => setEditing("new")}>New task</button>} />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search tasks or projects…" />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""}
                      onChange={(v) => list.setFilter("status", v)} options={opts(["todo", "in_progress", "review", "completed"])} />
        <FilterSelect label="Priority" allLabel="All priorities" value={list.filters.priority ?? ""}
                      onChange={(v) => list.setFilter("priority", v)} options={opts(["low", "medium", "high", "urgent"])} />
      </div>
      <ListSummary list={list} noun="tasks" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 onRowClick={(t) => setOpened(t)}
                 emptyTitle="No tasks found" emptyHint="Tasks appear here once a project manager assigns them."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      {editing && <TaskFormModal task={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {opened && <TaskDetailDialog taskId={opened.parent ?? opened.id} branch={opened.project_branch} canManage={canManage}
                                   onEdit={(t) => { setOpened(null); setEditing(t); }} onClose={() => setOpened(null)} />}
    </>
  );
}
