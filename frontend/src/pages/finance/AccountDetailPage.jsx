import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { parseApiError } from "../../utils/errors";
import { formatDate, formatMoney, titleCase } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import ErrorBanner from "../../components/common/ErrorBanner";
import EmptyState from "../../components/common/EmptyState";
import InfoGrid from "../../components/common/InfoGrid";
import StatusBadge from "../../components/common/StatusBadge";
import { Spinner } from "../../components/common/Spinner";

const COUNTED = ["confirmed", "reconciled"];

/** One bank account: its computed balance and every payment into it (only confirmed ones count). */
export default function AccountDetailPage() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["/bank-accounts/", id, "transactions"],
                       queryFn: async () => unwrap(await api.get(`/bank-accounts/${id}/transactions/`)) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBanner message={parseApiError(q.error).message} onRetry={q.refetch} />;
  const { account: a, payments } = q.data;
  const money = (v) => formatMoney(v, a.currency);
  return (
    <>
      <PageHeader title={<>{a.name} {!a.active && <StatusBadge status="inactive" />}</>} subtitle={`${a.branch_name} · ${a.currency}`}
                  actions={<Link className="btn btn-ghost" to="/finance/accounts">Back</Link>} />
      <section className="card">
        <InfoGrid items={[["Account number", a.account_number || null], ["Opening balance", money(a.opening_balance)],
          ["Confirmed payments", money(a.received)], ["Balance", <strong key="b" data-testid="account-balance">{money(a.balance)}</strong>]]} />
      </section>
      <section className="card panel-gap">
        <h3>Transactions</h3>
        {payments.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Payment</th><th>Invoice</th><th>Date</th><th>Method</th><th>Amount</th><th>Status</th></tr></thead>
              <tbody>
                {payments.map((p) => (
                  <tr key={p.id} className={COUNTED.includes(p.status) ? "" : "muted"}>
                    <td>{p.payment_number}</td>
                    <td><Link to={`/finance/invoices/${p.invoice}`}>{p.invoice_number}</Link></td>
                    <td>{formatDate(p.payment_date)}</td><td>{titleCase(p.method)}</td><td>{money(p.amount)}</td>
                    <td><StatusBadge status={p.status} />{!COUNTED.includes(p.status) && <small className="muted"> not in the balance</small>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No payments into this account yet" />}
      </section>
    </>
  );
}
