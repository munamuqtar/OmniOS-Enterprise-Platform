import { Link, useParams } from "react-router-dom";
import { useAuth } from "../../app/providers/auth-context";
import { useDetail } from "../../hooks/useDetail";
import { parseApiError } from "../../utils/errors";
import { formatDate, formatMoney } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import InfoGrid from "../../components/common/InfoGrid";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import { Spinner } from "../../components/common/Spinner";
import OrderLines from "./OrderLines";

export default function OrderDetailPage() {
  const { id } = useParams();
  const { hasRole } = useAuth();
  const order = useDetail("/sales-orders/", id);
  if (order.isLoading) return <Spinner />;
  if (order.error) return <ErrorBanner message={parseApiError(order.error).message} onRetry={order.refetch} />;
  const o = order.data;
  const link = (to, text, roles) => (hasRole(...roles) ? <Link to={to}>{text}</Link> : text);
  return (
    <>
      <PageHeader title={<>{o.order_number} <StatusBadge status={o.status} /></>} subtitle={`${o.client_name} · ${formatDate(o.order_date)}`}
                  actions={<Link className="btn btn-ghost" to="/sales/orders">Back</Link>} />
      <div className="section-grid">
        <section className="card">
          <h3>Order</h3>
          <InfoGrid items={[
            ["Customer", link(`/sales/customers/${o.client}`, o.client_name, ["sales", "finance", "project_manager"])],
            ["Quotation", link(`/sales/quotations/${o.quote}`, o.quote_number, ["sales", "finance"])],
            ["Branch", o.branch_name], ["Date", formatDate(o.order_date)],
            ["Project", o.project ? link(`/projects/${o.project}`, `${o.project_code} · ${o.project_name}`, ["project_manager", "sales", "finance"]) : null],
            ["Finance", o.finance_order ? <><StatusBadge key="s" status={o.finance_order.status} /> {o.finance_order.number}</> : null],
          ]} />
        </section>
        <section className="card">
          <h3>Totals</h3>
          <InfoGrid items={[["Untaxed", formatMoney(o.subtotal, o.currency)], ["Discount", formatMoney(o.discount, o.currency)],
            ["Tax", formatMoney(o.tax, o.currency)], ["Total", <strong key="t">{formatMoney(o.total, o.currency)}</strong>]]} />
        </section>
      </div>
      <section className="card panel-gap">
        <h3>Lines</h3>
        <OrderLines lines={o.lines} currency={o.currency} />
      </section>
    </>
  );
}
