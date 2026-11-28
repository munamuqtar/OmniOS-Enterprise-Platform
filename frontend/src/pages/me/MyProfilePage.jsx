import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { parseApiError } from "../../utils/errors";
import { formatDate, formatMoney, titleCase } from "../../utils/format";
import { hhmm, workingDaysLabel } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import InfoGrid from "../../components/common/InfoGrid";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import EmptyState from "../../components/common/EmptyState";
import { Spinner } from "../../components/common/Spinner";

export function BalanceTiles({ balance }) {
  return (
    <div className="stage-tiles">
      {Object.entries(balance).map(([type, b]) => (
        <div key={type} className="kpi">
          <span className="muted">{titleCase(type)} leave</span>
          <strong>{b.remaining ?? "No limit"}</strong>
          <small className="muted">{b.entitlement != null ? `of ${b.entitlement} days · ` : ""}{b.used} used{Number(b.pending) ? ` · ${b.pending} pending` : ""}</small>
        </div>
      ))}
    </div>
  );
}

export default function MyProfilePage() {
  const q = useQuery({ queryKey: ["/employees/", "me"], queryFn: async () => unwrap(await api.get("/employees/me/")) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBanner message={parseApiError(q.error).message} onRetry={q.refetch} />;
  const { employee: e, balance, approved_time_off: leave } = q.data;
  return (
    <>
      <PageHeader title={e.full_name} subtitle={`${e.position || "Employee"} · ${e.branch_name}`} />
      <div className="section-grid">
        <section className="card">
          <h3>Details</h3>
          <InfoGrid items={[["Employee number", e.employee_number], ["Email", e.email], ["Phone", e.phone || null],
            ["Department", e.work_department_label], ["Org. unit", e.department_name], ["Hire date", formatDate(e.hire_date)], ["Status", <StatusBadge key="s" status={e.status} />],
            ["Login", e.user_name]]} />
        </section>
        <section className="card">
          <h3>Working hours and pay</h3>
          <InfoGrid items={[["Working days", workingDaysLabel(e.working_days)], ["Hours", `${hhmm(e.work_start)} – ${hhmm(e.work_end)}`],
            ["Hours per day", e.hours_per_day], ["Monthly salary", e.salary != null ? formatMoney(e.salary, e.salary_currency) : null]]} />
        </section>
      </div>
      <h3 className="space-top">Leave balance ({new Date().getFullYear()})</h3>
      <BalanceTiles balance={balance} />
      <section className="card panel-gap">
        <h3>Approved time off</h3>
        {leave.length ? (
          <ul className="activity">
            {leave.map((t) => (
              <li key={t.id}><strong>{t.type_label}</strong> {formatDate(t.start_date)} – {formatDate(t.end_date)} ({t.days} day(s))
                <small className="muted">{t.reason}</small></li>
            ))}
          </ul>
        ) : <EmptyState title="No approved time off" />}
      </section>
    </>
  );
}
