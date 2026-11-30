import { useNavigate } from "react-router-dom";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { parseApiError } from "../../utils/errors";
import { formatDate, formatMoney } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import ListSummary, { ListTotals } from "../../components/tables/ListSummary";
import DataTable from "../../components/tables/DataTable";
import SearchBox, { FilterSelect } from "../../components/forms/SearchBox";

const ORDER_STATUSES = [{ value: "confirmed", label: "Confirmed" }, { value: "invoiced", label: "Invoiced" }];

export default function OrdersPage() {
  const list = usePaginatedList("/sales-orders/", {}, { urlState: true });
  const branches = useBranchOptions();
  const navigate = useNavigate();
  const columns = [
    { key: "order_number", header: "Order" },
    { key: "client_name", header: "Customer" },
    { key: "order_date", header: "Date", render: (r) => formatDate(r.order_date) },
    { key: "total", header: "Total", render: (r) => formatMoney(r.total, r.currency) },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "project_code", header: "Project", render: (r) => r.project_code ?? "—" },
    { key: "finance", header: "Finance", render: (r) => r.finance_order ? <StatusBadge status={r.finance_order.status} /> : "—" },
  ];
  return (
    <>
      <PageHeader title="Orders" subtitle="Every confirmed quotation becomes a sales order. Orders are read-only." />
      <div className="filters">
        <SearchBox value={list.searchInput} onChange={list.setSearchInput} placeholder="Search order, customer, quotation…" />
        <FilterSelect label="Status" allLabel="All statuses" value={list.filters.status ?? ""}
                      onChange={(v) => list.setFilter("status", v)} options={ORDER_STATUSES} />
        {branches.length > 1 && (
          <FilterSelect label="Branch" allLabel="All branches" value={list.filters.branch ?? ""}
                        onChange={(v) => list.setFilter("branch", v)} options={branches.map((b) => ({ value: b.id, label: b.name }))} />
        )}
      </div>
      <ListSummary list={list} noun="orders" />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 onRowClick={(r) => navigate(`/sales/orders/${r.id}`)}
                 emptyTitle="No orders yet" emptyHint="Orders appear when the branch manager confirms a quotation."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      <ListTotals totals={list.totals} labels={{ total: "Order value" }} />
    </>
  );
}
