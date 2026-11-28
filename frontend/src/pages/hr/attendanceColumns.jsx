import StatusBadge from "../../components/common/StatusBadge";
import { formatDate } from "../../utils/format";

const time = (v) => (v ? new Date(v).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" }) : "—");

export const attendanceColumns = (withEmployee) => [
  ...(withEmployee ? [{ key: "employee_name", header: "Employee" }, { key: "branch_name", header: "Branch" }] : []),
  { key: "date", header: "Date", render: (r) => formatDate(r.date) },
  { key: "check_in", header: "Check-in", render: (r) => time(r.check_in) },
  { key: "check_out", header: "Check-out", render: (r) => (r.check_out ? time(r.check_out) : <StatusBadge status="open" label="Open" />) },
  { key: "worked_hours", header: "Hours", render: (r) => (r.check_out ? r.worked_hours : "—") },
  { key: "flags", header: "Flags", render: (r) => (
    <span className="page-actions">
      {r.on_leave && <StatusBadge status="on_leave" />}
      {r.is_late && <StatusBadge status="late" label="Late" />}
      {r.left_early && <StatusBadge status="late" label="Left early" />}
    </span>
  ) },
];
