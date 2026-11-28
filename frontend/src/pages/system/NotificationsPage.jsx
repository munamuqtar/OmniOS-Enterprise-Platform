import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { parseApiError } from "../../utils/errors";
import { formatDateTime } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import DataTable from "../../components/tables/DataTable";
import { FilterSelect } from "../../components/forms/SearchBox";

export default function NotificationsPage() {
  const qc = useQueryClient();
  const list = usePaginatedList("/notifications/");
  const refresh = () => qc.invalidateQueries({ queryKey: ["/notifications/"] }) && qc.invalidateQueries({ queryKey: ["notifications"] });
  const read = useApiAction((id) => api.post(`/notifications/${id}/read/`), { onSuccess: refresh });
  const readAll = useApiAction(() => api.post("/notifications/read-all/"), { onSuccess: refresh });
  const columns = [
    { key: "title", header: "Notification", render: (r) => (
      <div className={r.is_read ? "" : "unread-row"}><strong>{r.title}</strong>{r.message && <small className="muted block">{r.message}</small>}</div>
    ) },
    { key: "created_at", header: "When", render: (r) => formatDateTime(r.created_at) },
    { key: "actions", header: "", render: (r) => !r.is_read && (
      <button className="btn btn-ghost" disabled={read.busy} onClick={() => read.run(r.id)}>Mark read</button>
    ) },
  ];
  return (
    <>
      <PageHeader title="Notifications" actions={<button className="btn btn-ghost" disabled={readAll.busy} onClick={() => readAll.run()}>Mark all read</button>} />
      <div className="filters">
        <FilterSelect label="Show" allLabel="All" value={list.filters.is_read ?? ""} onChange={(v) => list.setFilter("is_read", v)}
                      options={[{ value: "false", label: "Unread" }, { value: "true", label: "Read" }]} />
      </div>
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="You're all caught up" emptyHint="Approvals, hand-overs and payments show up here."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
    </>
  );
}
