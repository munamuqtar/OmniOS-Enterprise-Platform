import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useDetail } from "../../hooks/useDetail";
import { parseApiError } from "../../utils/errors";
import { formatDate, formatDateTime, formatMoney, formatNumber, titleCase } from "../../utils/format";
import PageHeader from "../../components/common/PageHeader";
import InfoGrid from "../../components/common/InfoGrid";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import EmptyState from "../../components/common/EmptyState";
import { Spinner } from "../../components/common/Spinner";
import ConfirmDialog from "../../components/modals/ConfirmDialog";
import ConvertQuoteDialog from "./ConvertQuoteDialog";
import { QUOTE_STATUS_LABEL } from "../../utils/workflow";

export default function QuoteDetailPage() {
  const { id } = useParams();
  const { user, hasRole } = useAuth();
  const qc = useQueryClient();
  const quote = useDetail("/quotes/", id);
  const approvals = useDetail("/quotes/", id, "approvals/");
  const [dialog, setDialog] = useState(null);          // "reject" | "convert"
  const [notice, setNotice] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["/quotes/"] });
  const post = (path, body) => async () => unwrap(await api.post(`/quotes/${id}/${path}/`, body));
  const submitQ = useApiAction(post("submit"), { onSuccess: refresh });
  const approveQ = useApiAction(post("approve"), { onSuccess: refresh });
  const reviseQ = useApiAction(post("revise"), { onSuccess: refresh });
  const rejectQ = useApiAction(async (reason) => unwrap(await api.post(`/quotes/${id}/reject/`, { reason })), { onSuccess: refresh });

  if (quote.isLoading) return <Spinner />;
  if (quote.error) return <ErrorBanner message={parseApiError(quote.error).message} onRetry={quote.refetch} />;
  const q = quote.data;
  const canWrite = hasRole("sales");
  const mine = (q.salesperson ?? q.created_by) === user.id;
  const lastRejection = [...(approvals.data ?? [])].reverse().find((a) => a.decision === "rejected");
  const actionError = submitQ.error || approveQ.error || reviseQ.error;
  const actionMessage = actionError && (Object.values(actionError.fields ?? {})[0] || actionError.message);

  return (
    <>
      <PageHeader title={<>{q.quote_number} <StatusBadge status={q.status} label={QUOTE_STATUS_LABEL[q.status]} /></>}
        subtitle={`Revision ${q.revision} · ${q.customer_name || q.client_name || q.lead_name}`}
        actions={
          <>
            <Link className="btn btn-ghost" to="/sales/quotations">Back</Link>
            {canWrite && ["draft", "rejected", "expired"].includes(q.status) && (
              <>
                <Link className="btn btn-ghost" to={`/sales/quotations/${id}/edit`}>Edit</Link>
                <button className="btn btn-primary" disabled={submitQ.busy} onClick={() => submitQ.run()}>Submit for approval</button>
              </>
            )}
            {hasRole("sales_manager") && q.status === "pending_approval" && !mine && (
              <>
                <button className="btn btn-primary" disabled={approveQ.busy} onClick={() => approveQ.run()}>Approve and confirm</button>
                <button className="btn btn-danger" onClick={() => setDialog("reject")}>Reject</button>
              </>
            )}
            {canWrite && q.status === "approved" && !q.sales_order && (
              <>
                <button className="btn btn-ghost" disabled={reviseQ.busy} onClick={() => reviseQ.run()}>Reopen for revision</button>
                {!q.converted_project && <button className="btn btn-primary" onClick={() => setDialog("convert")}>Convert to project</button>}
              </>
            )}
            {q.sales_order && <Link className="btn btn-primary" to={`/sales/orders/${q.sales_order.id}`}>Open order {q.sales_order.order_number}</Link>}
          </>
        } />
      <ErrorBanner message={actionMessage} />
      {notice && <div className="banner success">{notice}</div>}
      {q.status === "pending_approval" && mine && <div className="banner info">Waiting for the branch manager to approve and confirm this quotation. You cannot approve your own quote.</div>}
      {q.status === "expired" && <div className="banner error">This quotation expired on {formatDate(q.valid_until)}. Edit it with a new expiration date to reopen it.</div>}
      {q.sales_order && !notice && <div className="banner success">Confirmed: sales order {q.sales_order.order_number} was created, the project was handed over to Projects and the order is waiting in Finance.</div>}
      {q.status === "rejected" && lastRejection && <div className="banner error">Rejected: {lastRejection.reason}</div>}
      {q.converted_project && !q.sales_order && !notice && <div className="banner success">This quotation has been converted to a project.</div>}

      <div className="section-grid">
        <section className="card">
          <h3>Details</h3>
          <InfoGrid items={[["Customer", q.customer_name || q.client_name || q.lead_name], ["Email", q.customer_email || null],
            ["Opportunity", q.opportunity_name || null], ["Expiration date", formatDate(q.valid_until)],
            ["Currency", q.currency], ["Payment terms", q.payment_terms || null], ["Salesperson", q.salesperson_name ?? q.created_by_name],
            ["Notes", q.notes || null]]} />
        </section>
        <section className="card">
          <h3>Totals</h3>
          <InfoGrid items={[["Untaxed", formatMoney(q.subtotal, q.currency)], ["Discount", formatMoney(q.discount, q.currency)],
            ["Tax", formatMoney(q.tax, q.currency)], ["Total", <strong key="t">{formatMoney(q.total, q.currency)}</strong>]]} />
        </section>
      </div>

      <section className="card panel-gap">
        <h3>Order lines</h3>
        <div className="table-scroll">
          <table>
            <thead><tr><th>Description</th><th>Quantity</th><th>Unit</th><th>Unit price</th><th>Tax</th><th>Line total</th></tr></thead>
            <tbody>
              {q.items.map((i) => (
                <tr key={i.id}><td>{i.description}</td><td>{formatNumber(i.quantity)}</td><td>{titleCase(i.unit)}</td>
                  <td>{formatMoney(i.unit_price, q.currency)}</td>
                  <td>{i.tax_name ? `${i.tax_name} (${formatNumber(i.tax_rate)}%)` : Number(q.tax_rate) ? `${formatNumber(q.tax_rate)}%` : "—"}</td>
                  <td>{formatMoney(i.line_total, q.currency)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card panel-gap">
        <h3>Approval history</h3>
        {approvals.data?.length ? (
          <ul className="activity">
            {approvals.data.map((a, i) => (
              <li key={i}>
                <StatusBadge status={a.decision} /> by <strong>{a.actor_name}</strong> (revision {a.revision})
                {a.reason && <em> {a.reason}</em>}
                <small className="muted">{formatDateTime(a.created_at)}</small>
              </li>
            ))}
          </ul>
        ) : <EmptyState title="Not submitted yet" />}
      </section>

      <ConfirmDialog open={dialog === "reject"} title="Reject quotation" danger requireReason confirmLabel="Reject"
                     message="Tell the salesperson what to fix. They can correct the quotation and submit it again."
                     busy={rejectQ.busy} error={rejectQ.error?.message} onCancel={() => setDialog(null)}
                     onConfirm={async (reason) => { const r = await rejectQ.run(reason); if (r.ok) setDialog(null); }} />
      {dialog === "convert" && (
        <ConvertQuoteDialog quote={q} onClose={() => setDialog(null)}
                            onConverted={(p) => { setDialog(null); setNotice(`Project ${p.project_code} was created. It is in Draft until the project manager plans it.`); }} />
      )}
    </>
  );
}