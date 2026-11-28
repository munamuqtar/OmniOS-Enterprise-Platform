import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { parseApiError } from "../../utils/errors";
import { todayIso } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import ErrorBanner from "../../components/common/ErrorBanner";
import DataTable from "../../components/tables/DataTable";
import { FilterSelect } from "../../components/forms/SearchBox";
import { LookupField } from "../../components/forms/fields";
import { attendanceColumns } from "./attendanceColumns";

function Summary({ branch, employee }) {
  const [month, setMonth] = useState(todayIso().slice(0, 7));
  const q = useQuery({
    queryKey: ["/attendance/", "summary", month, branch, employee],
    queryFn: async () => unwrap(await api.get("/attendance/summary/", { params: { month, branch: branch || undefined, employee: employee || undefined } })),
  });
  const columns = [
    { key: "name", header: "Employee" }, { key: "branch", header: "Branch" },
    { key: "days_present", header: "Present" }, { key: "worked_hours", header: "Hours" },
    { key: "late", header: "Late" }, { key: "left_early", header: "Left early" },
    { key: "leave_days", header: "Leave" }, { key: "absent_days", header: "Absent" },
    { key: "working_days", header: "Working days" },
  ];
  return (
    <>
      <div className="filters">
        <label className="inline-field">Month <input className="input" type="month" value={month} onChange={(e) => setMonth(e.target.value)} /></label>
        <small className="muted">Absent counts working days so far without a check-in or approved leave.</small>
      </div>
      <ErrorBanner message={q.error && parseApiError(q.error).message} />
      <DataTable columns={columns} rows={q.data?.rows ?? []} loading={q.isLoading} rowKey="employee"
                 emptyTitle="No employees" />
    </>
  );
}

export default function AttendancePage() {
  const branches = useBranchOptions();
  const [tab, setTab] = useState("records");
  const list = usePaginatedList("/attendance/");
  const filterForm = { values: { employee: list.filters.employee ?? "" }, errors: {}, set: (k, v) => list.setFilter(k, v) };
  return (
    <>
      <PageHeader title="Attendance" subtitle="Check-ins of the employees in your branches." />
      <div className="tabs seg" role="tablist">
        {[["records", "Records"], ["summary", "Monthly summary"]].map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={`tab ${tab === k ? "active" : ""}`} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      <div className="filters">
        <div className="filter-lookup"><LookupField form={filterForm} name="employee" label="Employee" endpoint="/employees/"
                                                     labelOf={(e) => `${e.first_name} ${e.last_name}`} /></div>
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""}
                        onChange={(v) => list.setFilter("branch", v)} options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
        {tab === "records" && (
          <>
            <label className="inline-field">From <input className="input" type="date" value={list.filters.date_from ?? ""} onChange={(e) => list.setFilter("date_from", e.target.value)} /></label>
            <label className="inline-field">To <input className="input" type="date" value={list.filters.date_to ?? ""} onChange={(e) => list.setFilter("date_to", e.target.value)} /></label>
          </>
        )}
      </div>
      {tab === "records" ? (
        <DataTable columns={attendanceColumns(true)} rows={list.rows} loading={list.isLoading}
                   error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                   emptyTitle="No attendance found" emptyHint="Change the filters or the dates."
                   pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      ) : <Summary branch={list.filters.branch} employee={list.filters.employee} />}
    </>
  );
}
