import { formatMoney, formatNumber, titleCase } from "../../utils/format";

/** Lines of a sales order (also shown on the finance order, which uses the same lines). */
export default function OrderLines({ lines, currency }) {
  return (
    <div className="table-scroll">
      <table>
        <thead><tr><th>Description</th><th>Quantity</th><th>Unit</th><th>Unit price</th><th>Tax</th><th>Line total</th></tr></thead>
        <tbody>
          {lines.map((l, i) => (
            <tr key={l.id ?? i}>
              <td>{l.description}</td><td>{formatNumber(l.quantity)}</td><td>{titleCase(l.unit)}</td>
              <td>{formatMoney(l.unit_price, currency)}</td>
              <td>{Number(l.tax_rate) ? `${l.tax_name || "Tax"} (${formatNumber(l.tax_rate)}%)` : "—"}</td>
              <td>{formatMoney(l.line_total, currency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
