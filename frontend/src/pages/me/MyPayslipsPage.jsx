import { useState } from "react";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { parseApiError } from "../../utils/errors";
import { formatDateTime, formatMoney } from "../../utils/format";
import { periodLabel } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import DataTable from "../../components/tables/DataTable";
import PayslipView from "../hr/PayslipView";

export default function MyPayslipsPage() {
  const list = usePaginatedList("/payslips/");
  const [open, setOpen] = useState(null);
  const columns = [
    { key: "period", header: "Month", render: (r) => periodLabel(r.period) },
    { key: "base_salary", header: "Base", render: (r) => formatMoney(r.base_salary, r.currency) },
    { key: "net_pay", header: "Net pay", render: (r) => <strong>{formatMoney(r.net_pay, r.currency)}</strong> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "paid_at", header: "Paid", render: (r) => formatDateTime(r.paid_at) },
  ];
  return (
    <>
      <PageHeader title="My payslips" subtitle="Payslips appear once HR has confirmed them." />
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch} onRowClick={setOpen}
                 emptyTitle="No payslips yet" emptyHint="Your monthly payslips will be listed here."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      {open && <PayslipView slip={open} onClose={() => setOpen(null)} />}
    </>
  );
}
