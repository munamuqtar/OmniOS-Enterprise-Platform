import { describe, it, expect } from "vitest";
import { countWorkingDays, hhmm, periodLabel, workingDaysLabel } from "./hr";

describe("HR helpers", () => {
  it("counts working days like the server", () => {
    expect(countWorkingDays("2026-11-23", "2026-11-29")).toBe(5);                         // Mon..Sun
    expect(countWorkingDays("2026-11-28", "2026-11-29")).toBe(0);                         // weekend
    expect(countWorkingDays("2026-11-23", "2026-11-29", [0, 1, 2, 3, 4, 5])).toBe(6);    // six-day week
    expect(countWorkingDays("2026-11-25", "2026-11-23")).toBe(0);                         // end before start
  });
  it("formats schedules and periods", () => {
    expect(hhmm("08:30:00")).toBe("08:30");
    expect(workingDaysLabel([0, 4])).toBe("Mon, Fri");
    expect(periodLabel("2026-11-01")).toBe("November 2026");
  });
});
