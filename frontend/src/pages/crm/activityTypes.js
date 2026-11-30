import { formatDateTime } from "../../utils/format";

export const ACTIVITY_TYPES = [
  { value: "call", label: "Call" }, { value: "email", label: "Email" },
  { value: "meeting", label: "Meeting" }, { value: "todo", label: "To-do" },
];

const TYPE_LABEL = Object.fromEntries(ACTIVITY_TYPES.map((t) => [t.value, t.label]));

/** "Call: Call Nur, due Nov 30, 2026, 3:30 PM (overdue)". The card icon's tooltip and accessible name. */
export function describeActivity(a) {
  const due = a.due_at ? `due ${formatDateTime(a.due_at)}` : "no due date";
  return `${TYPE_LABEL[a.type] ?? "Activity"}: ${a.summary}, ${due}${a.overdue ? " (overdue)" : ""}`;
}
