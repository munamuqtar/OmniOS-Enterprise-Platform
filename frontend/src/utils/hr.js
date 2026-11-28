export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const TIME_OFF_TYPES = [
  { value: "annual", label: "Annual" }, { value: "sick", label: "Sick" },
  { value: "unpaid", label: "Unpaid" }, { value: "other", label: "Other" },
];
export const EXPENSE_CATEGORIES = [
  { value: "travel", label: "Travel" }, { value: "transport", label: "Local transport" }, { value: "meals", label: "Meals" },
  { value: "accommodation", label: "Accommodation" }, { value: "supplies", label: "Supplies" }, { value: "other", label: "Other" },
];
export const RECEIPT_ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp";
export const RECEIPT_MAX_MB = 2;

/** "08:00:00" -> "08:00" */
export const hhmm = (t) => (t ? String(t).slice(0, 5) : "—");

export const workingDaysLabel = (days = []) => days.map((d) => WEEKDAYS[d]).join(", ");

/** Calendar days between two ISO dates that fall on the given weekdays (0 = Monday). Mirrors the server. */
export function countWorkingDays(start, end, workingDays = [0, 1, 2, 3, 4]) {
  if (!start || !end || end < start) return 0;
  const [y1, m1, d1] = start.split("-").map(Number);
  const [y2, m2, d2] = end.split("-").map(Number);
  const day = new Date(y1, m1 - 1, d1);
  const last = new Date(y2, m2 - 1, d2);
  let n = 0;
  while (day <= last) {
    if (workingDays.includes((day.getDay() + 6) % 7)) n += 1;
    day.setDate(day.getDate() + 1);
  }
  return n;
}

export const periodLabel = (period) => {
  if (!period) return "—";
  const [y, m] = period.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
};

/** Downloads a protected file with the user's token (receipts are never public links). */
export async function downloadProtected(api, url, fallbackName = "receipt") {
  const res = await api.get(url, { responseType: "blob" });
  const name = /filename="?([^"]+)"?/.exec(res.headers?.["content-disposition"] ?? "")?.[1] ?? fallbackName;
  const href = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  a.click();
  URL.revokeObjectURL(href);
}
