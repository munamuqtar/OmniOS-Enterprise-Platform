import { titleCase } from "../../utils/format";

const TONES = {
  green: ["active", "approved", "invoiced", "reimbursed", "present", "paid", "completed", "won", "qualified", "converted", "confirmed", "reconciled", "hired", "open", "closed_won"],
  blue: ["new", "proposition", "issued", "in_progress", "contacted", "planned", "interview", "screening", "qualification", "proposal", "negotiation"],
  amber: ["to_plan", "needs_planning", "partial", "to_invoice", "pending", "pending_approval", "submitted", "review", "partially_paid", "on_hold", "evaluation", "offered", "on_leave"],
  red: ["unpaid", "expired", "late", "rejected", "overdue", "cancelled", "lost", "unqualified", "terminated", "suspended"],
};

const toneOf = (status) =>
  Object.entries(TONES).find(([, list]) => list.includes(status))?.[0] ?? "gray";

export default function StatusBadge({ status, label }) {
  if (!status) return null;
  return <span className={`badge ${toneOf(status)}`}>{label ?? titleCase(status)}</span>;
}