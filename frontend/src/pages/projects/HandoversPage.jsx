import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatMoney } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import DataTable from "../../components/tables/DataTable";

/** Projects created automatically from confirmed quotations. A branch PM takes each one over. */
export default function HandoversPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["/projects/", "handovers"], queryFn: async () => unwrap(await api.get("/projects/handovers/")) });
  const takeOver = useApiAction(async (id) => unwrap(await api.post(`/projects/${id}/take-over/`)),
                                { onSuccess: () => qc.invalidateQueries({ queryKey: ["/projects/"] }) });
  const columns = [
    { key: "project_code", header: "Project" },
    { key: "name", header: "Name" },
    { key: "client_name", header: "Customer" },
    { key: "quote", header: "Quotation", render: (r) => r.sales_order?.quote_number },
    { key: "order", header: "Order", render: (r) => r.sales_order?.order_number },
    { key: "budget", header: "Value", render: (r) => formatMoney(r.budget, r.sales_order?.currency) },
    { key: "created_at", header: "Handed over", render: (r) => formatDate(r.created_at) },
    { key: "status", header: "Status", render: (r) => (
      <span className="inline">{<StatusBadge status={r.status} />}{r.needs_planning && <StatusBadge status="needs_planning" label="Needs planning" />}</span>
    ) },
    { key: "dates", header: "Planned", render: (r) => (r.start_date && r.end_date ? `${formatDate(r.start_date)} – ${formatDate(r.end_date)}` : "—") },
    { key: "manager", header: "Project manager", render: (r) => r.manager_name ?? (
      <button className="btn btn-primary" disabled={takeOver.busy}
              onClick={(e) => { e.stopPropagation(); takeOver.run(r.id); }}>Take over</button>
    ) },
  ];
  return (
    <>
      <PageHeader title="Approved quotation hand-overs" subtitle="Each confirmed quotation becomes a project to plan. Take it over, then set its planned dates."
                  actions={<Link className="btn btn-ghost" to="/projects">All projects</Link>} />
      {takeOver.error && <div className="banner error" role="alert">{firstError(takeOver.error)}</div>}
      <DataTable columns={columns} rows={q.data ?? []} loading={q.isLoading}
                 error={q.error && parseApiError(q.error).message} onRetry={q.refetch}
                 onRowClick={(r) => navigate(`/projects/${r.id}`)}
                 emptyTitle="No hand-overs yet" emptyHint="They appear when a quotation in your branch is confirmed." />
    </>
  );
}
