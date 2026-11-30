import { formatDate, titleCase } from "./format";

// How each filter reads in "Showing 23 invoices · Status: Issued, Overdue". Flags read as a phrase.
const LABELS = {
  status: "Status", status__in: "Status", stage: "Stage", stage__in: "Stage", type: "Type", priority: "Priority",
  work_department: "Department", category: "Category", source: "Source", currency: "Currency",
  branch: "Branch", present_on: "Present on", active_on: "Off on", due_date: "Due", due_before: "Due before",
  date_from: "From", date_to: "To", payment_status: "Payment", activity_due: "Activity due",
};
const FLAGS = {
  mine: "Mine only", managed_by_me: "Projects I manage", activity_mine: "My activities", to_confirm: "Waiting for my decision",
  project__isnull: { true: "Not on a project", false: "On a project" },
};
const DATE_KEYS = new Set(["present_on", "active_on", "due_date", "due_before", "date_from", "date_to"]);

export function describeFilters(filters, branchName = () => null) {
  return Object.entries(filters).map(([key, value]) => {
    if (key in FLAGS) {
      const flag = FLAGS[key];
      return { key, text: typeof flag === "string" ? flag : flag[value] ?? `${titleCase(key)}: ${value}` };
    }
    const label = LABELS[key] ?? titleCase(key.replace(/__in$/, ""));
    let shown;
    if (key === "branch") shown = branchName(value) ?? "Selected branch";
    else if (DATE_KEYS.has(key)) shown = formatDate(value);
    else if (/^[0-9a-f-]{36}$/i.test(value)) shown = "Selected";
    else shown = value.split(",").map(titleCase).join(", ");
    return { key, text: `${label}: ${shown}` };
  });
}
