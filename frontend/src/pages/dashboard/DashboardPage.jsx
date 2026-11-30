import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Banknote, CalendarCheck, Clock, ListChecks, Plane, Receipt } from "lucide-react";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { parseApiError } from "../../utils/errors";
import { displayName, formatKpi, greeting, titleCase, todayLong } from "../../utils/format";
import ErrorBanner from "../../components/common/ErrorBanner";
import KpiCard, { KpiSkeleton } from "./KpiCard";
import DashboardSection from "./DashboardSection";
import { cardLink } from "./drilldown";

const DASHBOARDS = [
  { key: "executive", label: "Executive", endpoint: "/dashboard/executive/", roles: [] },
  { key: "hr", label: "HR", endpoint: "/dashboard/hr/", roles: ["hr"] },
  { key: "sales", label: "Sales", endpoint: "/dashboard/sales/", roles: ["sales"] },
  { key: "projects", label: "Projects", endpoint: "/dashboard/projects/", roles: ["project_manager"] },
  { key: "finance", label: "Finance", endpoint: "/dashboard/finance/", roles: ["finance", "finance_team"] },
];

// Status breakdowns are drawn as donuts. Money-by-stage stays a bar list.
const variantFor = (key) => (/(by_status|by_stage|pipeline|reconciliation_status)$/.test(key) && !/value/.test(key) ? "donut" : "bars");

function KpiGrid({ kpis, drilldown = {}, labels = {}, format = formatKpi }) {
  const { hasRole } = useAuth();
  return (
    <div className="kpi-grid">
      {Object.entries(kpis).map(([k, v], i) => {
        const label = labels[k] ?? titleCase(k);            // bank cards are named by the server
        const link = cardLink(drilldown[k], v, label, hasRole);
        return <KpiCard key={k} name={k} index={i} label={label} value={format(v)} to={link?.to} ariaLabel={link?.ariaLabel} />;
      })}
    </div>
  );
}

function DashboardView({ endpoint, branch }) {
  const q = useQuery({
    queryKey: ["dashboard", endpoint, branch],
    queryFn: async () => unwrap(await api.get(endpoint, { params: branch ? { branch } : {} })),
    refetchInterval: 30000,          // dashboards stay live
    refetchOnWindowFocus: true,
  });
  if (q.isLoading) return <KpiSkeleton />;
  if (q.error) return <ErrorBanner message={parseApiError(q.error).message} onRetry={q.refetch} />;
  const { kpis, drilldown, labels, ...sections } = q.data;
  return (
    <>
      <KpiGrid kpis={kpis} drilldown={drilldown} labels={labels} />
      <div className="section-grid">
        {Object.entries(sections).map(([k, v]) => (
          <DashboardSection key={k} title={titleCase(k)} data={v} variant={variantFor(k)} />
        ))}
      </div>
    </>
  );
}

function EmployeeHome({ user, embedded = false }) {
  const q = useQuery({ queryKey: ["dashboard", "/dashboard/me/"], refetchInterval: 60000,
                       queryFn: async () => unwrap(await api.get("/dashboard/me/")) });
  const links = [
    ["/me/attendance", CalendarCheck, "My attendance", q.data?.checked_in_since ? "You are checked in" : "Check in or out"],
    ...(user.work_department === "project" ? [
      ["/my/tasks", ListChecks, "My tasks", "Update progress on your assigned work"],
      ["/my/timesheets", Clock, "My timesheets", "Log hours and track approvals"]] : []),
    ["/me/time-off", Plane, "My time off", "Request leave and see your balance"],
    ["/me/expenses", Receipt, "My expenses", "Claim and follow reimbursements"],
    ["/me/payslips", Banknote, "My payslips", "Monthly pay, once confirmed"],
  ];
  return (
    <>
      {!embedded && (
        <section className="hero">
          <div>
            <span className="eyebrow">{todayLong()}</span>
            <h2>{greeting()}, {displayName(user)}</h2>
            <p className="muted">Your work at a glance.</p>
          </div>
        </section>
      )}
      {q.isLoading ? <KpiSkeleton /> : q.error ? <ErrorBanner message={parseApiError(q.error).message} onRetry={q.refetch} /> : (
        <KpiGrid kpis={q.data.kpis} drilldown={q.data.drilldown} format={(v) => (v == null ? "No limit" : formatKpi(v))} />
      )}
      <div className="kpi-grid">
        {links.map(([to, Icon, title, text], i) => (
          <Link key={to} to={to} className={`kpi-card link-card tone-${i % 4}`}>
            <span className="kpi-icon"><Icon size={22} /></span>
            <div className="kpi-body"><strong className="small">{title}</strong><span>{text}</span></div>
          </Link>
        ))}
      </div>
    </>
  );
}

export default function DashboardPage() {
  const { user, hasRole } = useAuth();
  const isEmployee = user.roles.includes("employee");
  const available = [...DASHBOARDS.filter((d) => hasRole(...d.roles)),
                     ...(isEmployee ? [{ key: "me", label: "My work", roles: ["employee"] }] : [])];
  // The tab and the branch live in the URL (?tab=finance&branch=…), so Back from a card's list returns to the same view.
  const [params, setParams] = useSearchParams();
  const activeKey = params.get("tab") ?? available[0]?.key;
  const branch = params.get("branch") ?? "";
  const update = (key, value) => setParams((p) => {
    const next = new URLSearchParams(p);
    if (value) next.set(key, value); else next.delete(key);
    return next;
  }, { replace: true });
  const setActiveKey = (key) => update("tab", key);
  const setBranch = (id) => update("branch", id);
  const branches = useBranchOptions();

  if (!available.length || (available.length === 1 && isEmployee)) return <EmployeeHome user={user} />;
  const active = available.find((d) => d.key === activeKey) ?? available[0];
  const branchName = branches.find((b) => b.id === branch)?.name;

  return (
    <>
      <section className="hero">
        <div>
          <span className="eyebrow">{todayLong()}</span>
          <h2>{greeting()}, {displayName(user)}</h2>
          <p className="muted">{active.label} overview for {branchName ?? (branches.length > 1 ? "all your branches" : "your branch")}. Figures update live.</p>
        </div>
        {branches.length > 1 && (
          <select className="input" aria-label="Branch" value={branch} onChange={(e) => setBranch(e.target.value)}>
            <option value="">All branches</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </section>
      {available.length > 1 && (
        <div className="tabs seg" role="tablist">
          {available.map((d) => (
            <button key={d.key} role="tab" aria-selected={d.key === active.key}
                    className={`tab ${d.key === active.key ? "active" : ""}`} onClick={() => setActiveKey(d.key)}>
              {d.label}
            </button>
          ))}
        </div>
      )}
      {active.key === "me" ? <EmployeeHome user={user} embedded />
        : <DashboardView key={`${active.key}-${branch}`} endpoint={active.endpoint} branch={branch} />}
    </>
  );
}