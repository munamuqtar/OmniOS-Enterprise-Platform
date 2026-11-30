export const PROJECT_NEXT = {
  to_plan: ["cancelled"],               // planned through "Plan project", which sets the dates
  draft: ["planned", "cancelled"],
  planned: ["active", "on_hold", "cancelled"],
  active: ["on_hold", "completed", "cancelled"],
  on_hold: ["active", "cancelled"],
  completed: [],
  cancelled: [],
};

export const TASK_NEXT = {
  todo: ["in_progress"],
  in_progress: ["todo", "review"],
  review: ["in_progress", "completed"],
  completed: ["in_progress"],
};

/** Employees can move their own work around, but only a project manager can complete or reopen a task. */
export function taskMoves(status, isManager) {
  return (TASK_NEXT[status] ?? []).filter((s) => isManager || (s !== "completed" && status !== "completed"));
}

export const PAYMENT_ACTIONS = {
  pending: ["confirm", "reject"],
  confirmed: ["reconcile", "reject"],
  reconciled: [],
  rejected: [],
};

/** Invoice lines are grouped per task, exactly like the server does. */
export function groupHoursByTask(rows) {
  const map = new Map();
  rows.forEach((r) => map.set(r.task_id, (map.get(r.task_id) ?? 0) + Number(r.hours)));
  return [...map].map(([task_id, hours]) => ({ task_id, hours }));
}

export const RECRUIT_NEXT = {
  applied: ["screening", "rejected"],
  screening: ["interview", "rejected"],
  interview: ["evaluation", "rejected"],
  evaluation: ["offered", "rejected"],
  offered: ["hired", "rejected"],
  hired: [],
  rejected: [],
};

/** Kanban columns, in order. "lost" is an action with a reason, not a column. */
export const OPP_STAGES = ["new", "qualified", "proposition", "approved"];
export const OPP_STAGE_LABEL = { new: "New", qualified: "Qualified", proposition: "Proposition", approved: "Approved", lost: "Lost" };

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_RE = /^\+?[0-9][0-9 ()-]{5,24}$/;
export const isEmail = (v) => EMAIL_RE.test(String(v ?? "").trim());
export const isPhone = (v) => PHONE_RE.test(String(v ?? "").trim());

/** A customer typed into the quotation form. */
export function validateNewCustomer(c) {
  const errors = {};
  if (!String(c.name ?? "").trim()) errors.name = "Enter the customer's name.";
  if (!isEmail(c.email)) errors.email = "Enter a valid email address, for example name@company.com.";
  if (!String(c.phone ?? "").trim()) errors.phone = "Enter the customer's phone.";
  else if (!isPhone(c.phone)) errors.phone = "Enter a valid phone number: digits, spaces, dashes and an optional leading +.";
  return errors;
}

/** Same rules as the server, so most mistakes are shown before saving. */
export function validateOpportunity(v) {
  const errors = {};
  if (!String(v.name ?? "").trim()) errors.name = "Enter the opportunity name.";
  if (!String(v.contact_name ?? "").trim()) errors.contact_name = "Enter the contact name.";
  if (!EMAIL_RE.test(String(v.contact_email ?? "").trim())) errors.contact_email = "Enter a valid email address, for example name@company.com.";
  const phone = String(v.contact_phone ?? "").trim();
  if (!phone) errors.contact_phone = "Enter the contact phone.";
  else if (!PHONE_RE.test(phone)) errors.contact_phone = "Enter a valid phone number: digits, spaces, dashes and an optional leading +.";
  if (!(Number(v.expected_revenue) > 0)) errors.expected_revenue = "Expected revenue must be greater than 0.";
  return errors;
}

/** Display names for quotation statuses (approving a quotation is what confirms it). */
export const QUOTE_STATUS_LABEL = {
  draft: "Draft", submitted: "Submitted", pending_approval: "Waiting approval", approved: "Confirmed",
  rejected: "Rejected", expired: "Expired",
};

export const UNITS = [
  { value: "hours", label: "Hours" }, { value: "days", label: "Days" },
  { value: "pieces", label: "Pieces" }, { value: "months", label: "Months" },
];
