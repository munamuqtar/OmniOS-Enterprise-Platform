import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LogIn, LogOut } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDateTime } from "../../utils/format";
import { hhmm, workingDaysLabel } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import DataTable from "../../components/tables/DataTable";
import { Spinner } from "../../components/common/Spinner";
import { attendanceColumns } from "../hr/attendanceColumns";

export default function MyAttendancePage() {
  const qc = useQueryClient();
  const today = useQuery({ queryKey: ["/attendance/", "today"], queryFn: async () => unwrap(await api.get("/attendance/today/")) });
  const list = usePaginatedList("/attendance/");
  const refresh = () => qc.invalidateQueries({ queryKey: ["/attendance/"] });
  const checkIn = useApiAction(async () => unwrap(await api.post("/attendance/check-in/")), { onSuccess: refresh });
  const checkOut = useApiAction(async () => unwrap(await api.post("/attendance/check-out/")), { onSuccess: refresh });
  const error = firstError(checkIn.error || checkOut.error);

  if (today.isLoading) return <Spinner />;
  if (today.error) return <ErrorBanner message={parseApiError(today.error).message} onRetry={today.refetch} />;
  const t = today.data;
  return (
    <>
      <PageHeader title="My attendance" subtitle={`Your hours: ${workingDaysLabel(t.schedule.working_days)}, ${hhmm(t.schedule.start)} – ${hhmm(t.schedule.end)}`} />
      <ErrorBanner message={error} />
      {t.on_leave && <div className="banner info">You are on approved leave today, so no late or early warnings are recorded.</div>}
      <section className="card panel-gap attendance-now">
        {t.open ? (
          <>
            <div><span className="muted">Checked in since</span><strong>{formatDateTime(t.open.check_in)}</strong>
              {t.open.is_late && <StatusBadge status="late" label="Late" />}</div>
            <button className="btn btn-primary btn-lg" disabled={checkOut.busy} onClick={() => checkOut.run()}>
              <LogOut size={18} aria-hidden="true" /> {checkOut.busy ? "Checking out…" : "Check out"}
            </button>
          </>
        ) : (
          <>
            <div><span className="muted">You are not checked in</span>
              <strong>{t.records.length ? `${t.records.length} record(s) today` : "Start your day"}</strong></div>
            <button className="btn btn-primary btn-lg" disabled={checkIn.busy} onClick={() => checkIn.run()}>
              <LogIn size={18} aria-hidden="true" /> {checkIn.busy ? "Checking in…" : "Check in"}
            </button>
          </>
        )}
      </section>
      <DataTable columns={attendanceColumns(false)} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="No attendance yet" emptyHint="Your check-ins appear here."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
    </>
  );
}
