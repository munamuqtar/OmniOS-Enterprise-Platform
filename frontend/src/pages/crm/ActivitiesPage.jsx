import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, titleCase } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import ListSummary from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";
import { ACTIVITY_TYPES } from "./activityTypes";
import ActivityIcon from "./ActivityIcon";

const STATUSES = ["planned", "done"].map((v) => ({ value: v, label: titleCase(v) }));
const WHOSE = [{ value: "true", label: "Assigned to me" }];

/** Planned and done activities across the opportunities the user may see. Dashboard cards link here. */
export default function ActivitiesPage() {
  const qc = useQueryClient();
  const list = usePaginatedList("/activities/", { mine: "true", status: "planned" }, { urlState: true });
  const done = useApiAction(async (id) => unwrap(await api.post(`/activities/${id}/done/`)), {
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["/activities/"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); },
  });
  const columns = [
    { key: "due_date", header: "Due", render: (r) => <>{formatDate(r.due_date)} {r.overdue && <span className="badge red">Overdue</span>}</> },
    { key: "type", header: "Type", render: (r) => <span className="inline"><ActivityIcon type={r.type} /> {r.type_label}</span> },
    { key: "summary", header: "Summary" },
    { key: "opportunity_name", header: "Opportunity" },
    { key: "assigned_to_name", header: "Assigned to", render: (r) => r.assigned_to_name ?? "—" },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "actions", header: "", render: (r) => r.status === "planned" && (
      <button className="btn btn-ghost" disabled={done.busy} onClick={() => done.run(r.id)}>Mark done</button>) },
  ];
  return (
    <>
      <PageHeader title="Activities" subtitle="Calls, meetings, e-mails and to-dos planned on your opportunities" />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search summary or opportunity…" />
        <FilterSelect label="Whose" allLabel="Everyone I can see" value={list.filters.mine ?? ""}
                      onChange={(v) => list.setFilter("mine", v)} options={WHOSE} />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""}
                      onChange={(v) => list.setFilter("status", v)} options={STATUSES} />
        <FilterSelect label="Type" allLabel="All types" value={list.filters.type ?? ""}
                      onChange={(v) => list.setFilter("type", v)} options={ACTIVITY_TYPES} />
      </div>
      <ErrorBanner message={firstError(done.error)} />
      <ListSummary list={list} noun="activities" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="No activities" emptyHint="Plan activities from an opportunity card."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
    </>
  );
}
