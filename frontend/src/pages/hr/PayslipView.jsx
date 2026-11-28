import Modal from "../../components/modals/Modal";
import InfoGrid from "../../components/common/InfoGrid";
import StatusBadge from "../../components/common/StatusBadge";
import { formatDateTime, formatMoney } from "../../utils/format";
import { periodLabel } from "../../utils/hr";

export default function PayslipView({ slip: s, onClose, footer }) {
  const m = (v) => formatMoney(v, s.currency);
  return (
    <Modal title={`Payslip ${periodLabel(s.period)}: ${s.employee_name}`} onClose={onClose} footer={footer}>
      <InfoGrid items={[
        ["Employee", `${s.employee_name} (${s.employee_number})`], ["Branch", s.branch_name],
        ["Status", <StatusBadge key="s" status={s.status} />], ["Working days", s.working_days],
        ["Base salary", m(s.base_salary)], ["Allowances", m(s.allowances)], ["Deductions", `− ${m(s.deductions)}`],
        [`Unpaid leave (${s.unpaid_leave_days} day(s))`, `− ${m(s.unpaid_leave_deduction)}`],
        ["Net pay", <strong key="n">{m(s.net_pay)}</strong>],
        ["Paid", s.paid_at ? `${formatDateTime(s.paid_at)} · ${s.payment_reference}` : null], ["Notes", s.notes || null],
      ]} />
      {s.status === "paid" && <p className="muted">The payment is simulated: no money was moved.</p>}
    </Modal>
  );
}
