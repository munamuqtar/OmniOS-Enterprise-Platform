import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import OpportunitiesPage from "./OpportunitiesPage";

vi.mock("../../services/api/client", () => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  unwrap: (res) => res.data,
}));

const DUE_LOCAL = "2099-03-04T15:30";                     // what the datetime-local input holds
let card, planned;
const column = (stage, cards) => ({ stage, label: stage, count: cards.length, expected_revenue: 0, cards });
const board = () => ({ lost_count: 0, columns: [column("new", [card]), column("qualified", []), column("proposition", []), column("approved", [])] });

function setup(path = "/crm/opportunities") {
  const user = { id: "me", username: "sagal", roles: ["employee"], access: ["employee", "sales"], work_department: "sales",
                 branches: [{ id: "b1", name: "Mogadishu" }] };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter initialEntries={[path]}><OpportunitiesPage /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

const trigger = () => screen.findByRole("button", { name: /Schedule an activity for Fleet deal|^Next activity\./ });
const popover = () => screen.queryByRole("dialog", { name: "Activities: Fleet deal" });

describe("Activity popover on kanban cards and list rows", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    card = { id: "o1", name: "Fleet deal", contact_name: "Ayaan", expected_revenue: "3000", stage: "new", branch: "b1",
             quote_count: 0, priority: 0, next_activity: null };
    planned = [];
    api.get.mockImplementation(async (url, cfg) => {
      if (url === "/opportunities/board/") return { data: board() };
      if (url === "/opportunities/") return { data: { count: 1, next: null, results: [card], totals: { expected_revenue: "3000" } } };
      if (url === "/activities/") return { data: { count: planned.length, results: planned, params: cfg?.params } };
      if (url === "/lookups/users/") return { data: [{ id: "u2", name: "Colleague" }, { id: "me", name: "Sagal Ali" }] };
      return { data: [] };
    });
    api.post.mockImplementation(async (url, body) => {
      if (url !== "/activities/") return { data: {} };
      const act = { id: "a1", ...body, type_label: "Call", status: "planned", overdue: false, assigned_to_name: "Sagal Ali" };
      planned = [act];
      card = { ...card, next_activity: { id: "a1", type: body.type, summary: body.summary, due_at: body.due_at, overdue: false } };
      return { data: act };
    });
  });

  it("shows a clock icon; clicking it opens the popover, not the card, and Escape closes it", async () => {
    setup();
    const icon = await trigger();
    expect(icon.querySelector("svg.lucide-clock")).not.toBeNull();
    expect(icon).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(icon);
    expect(popover()).toBeInTheDocument();
    expect(icon).toHaveAttribute("aria-expanded", "true");
    expect(screen.queryByRole("dialog", { name: /Opportunity: Fleet deal/ })).toBeNull();     // the card did not open
    expect(within(popover()).getByText("Nothing planned.")).toBeInTheDocument();
    expect(api.get).toHaveBeenCalledWith("/activities/", { params: { opportunity: "o1", status: "planned" } });
    expect(popover()).toContainElement(document.activeElement);                               // focus moved in
    await userEvent.keyboard("{Escape}");
    expect(popover()).toBeNull();
    expect(document.activeElement).toBe(icon);                                                // and back to the icon
  });

  it("closes on a click outside, and keeps Tab inside while open", async () => {
    setup();
    await userEvent.click(await trigger());
    const box = popover();
    for (let i = 0; i < 6; i += 1) {
      await userEvent.tab();
      expect(box).toContainElement(document.activeElement);
    }
    fireEvent.mouseDown(document.body);
    expect(popover()).toBeNull();
  });

  it("schedules a Call with a date and time, refreshes the board, and the card shows a phone icon", async () => {
    setup();
    await userEvent.click(await trigger());
    await userEvent.click(within(popover()).getByRole("button", { name: /Schedule an activity/ }));
    const form = within(popover()).getByRole("form", { name: "Schedule an activity" });
    expect(within(form).getByLabelText(/^Activity type/)).toHaveValue("call");
    expect([...within(form).getByLabelText(/^Activity type/).options].map((o) => o.textContent)).toEqual(["— select —", "Call", "Email", "Meeting", "To-do"]);
    await waitFor(() => expect(within(form).getByLabelText(/^Assigned to/)).toHaveValue("me"));     // defaults to me
    await userEvent.type(within(form).getByLabelText(/^Summary/), "Call Ayaan about the fleet size");
    const due = within(form).getByLabelText(/^Due date and time/);
    expect(due).toHaveAttribute("type", "datetime-local");
    fireEvent.change(due, { target: { value: DUE_LOCAL } });
    const boardCalls = api.get.mock.calls.filter(([u]) => u === "/opportunities/board/").length;
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/activities/", {
      opportunity: "o1", type: "call", summary: "Call Ayaan about the fleet size",
      due_at: new Date(DUE_LOCAL).toISOString(), assigned_to: "me" }));
    await waitFor(() => expect(api.get.mock.calls.filter(([u]) => u === "/opportunities/board/").length).toBeGreaterThan(boardCalls));
    const icon = await screen.findByRole("button", { name: /^Next activity\. Call: Call Ayaan about the fleet size, due Mar 4, 2099, 3:30 PM\. Open activities$/ });
    expect(icon.querySelector("svg.lucide-phone")).not.toBeNull();
    expect(icon).not.toHaveClass("overdue");
    expect(icon).toHaveAttribute("title", "Call: Call Ayaan about the fleet size, due Mar 4, 2099, 3:30 PM");
    expect(await within(popover()).findByText("Call Ayaan about the fleet size")).toBeInTheDocument();   // listed in the popover
  });

  it("requires a summary and a due date and time in the future", async () => {
    setup();
    await userEvent.click(await trigger());
    await userEvent.click(within(popover()).getByRole("button", { name: /Schedule an activity/ }));
    const form = within(popover()).getByRole("form", { name: "Schedule an activity" });
    fireEvent.change(within(form).getByLabelText(/^Due date and time/), { target: { value: "2001-01-01T09:00" } });
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(within(form).getByText("Describe the activity.")).toBeInTheDocument();
    expect(within(form).getByText("The due date and time cannot be in the past.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("an overdue next activity is red; the popover marks it done or deletes it", async () => {
    planned = [{ id: "a9", type: "meeting", type_label: "Meeting", summary: "Site visit", due_at: "2020-01-01T06:00:00Z", overdue: true, status: "planned" }];
    card.next_activity = { id: "a9", type: "meeting", summary: "Site visit", due_at: "2020-01-01T06:00:00Z", overdue: true };
    api.delete.mockResolvedValue({ data: {} });
    setup();
    const icon = await screen.findByRole("button", { name: /^Next activity\. Meeting: Site visit, .* \(overdue\)/ });
    expect(icon).toHaveClass("overdue");
    expect(icon.querySelector("svg.lucide-users")).not.toBeNull();
    await userEvent.click(icon);
    const item = (await within(popover()).findByText("Site visit")).closest("li");
    expect(item).toHaveClass("overdue");
    await userEvent.click(within(item).getByRole("button", { name: 'Mark "Site visit" done' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/activities/a9/done/"));
    await userEvent.click(within(item).getByRole("button", { name: 'Delete "Site visit"' }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/activities/a9/"));
  });

  it("pressing the icon never starts dragging the card, while dragging the card itself still works", async () => {
    setup();
    const icon = await trigger();
    const article = icon.closest("article");
    const data = { setData: vi.fn(), effectAllowed: "" };
    fireEvent.pointerDown(icon);
    fireEvent.pointerLeave(icon);                          // a real drag leaves the icon before dragstart fires
    fireEvent.pointerOut(icon);
    const notPrevented = fireEvent.dragStart(article, { dataTransfer: data });
    expect(notPrevented).toBe(false);                     // the drag was cancelled
    expect(data.setData).not.toHaveBeenCalled();
    expect(popover()).toBeNull();                         // and nothing opened
    fireEvent.pointerUp(window);                           // released anywhere: the card can be dragged again
    fireEvent.dragStart(article, { dataTransfer: data });
    expect(data.setData).toHaveBeenCalledWith("text/plain", "o1");
    expect(fireEvent.dragStart(icon, { dataTransfer: data })).toBe(false);   // the icon itself is not draggable
  });

  it("on a list row the icon opens the popover and not the row's form", async () => {
    setup("/crm/opportunities?view=list");
    const row = (await screen.findByText("Fleet deal")).closest("tr");
    await userEvent.click(within(row).getByRole("button", { name: /Schedule an activity for Fleet deal/ }));
    expect(popover()).toBeInTheDocument();
    await userEvent.click(within(popover()).getByRole("button", { name: /Schedule an activity/ }));
    await userEvent.type(within(popover()).getByLabelText(/^Summary/), "x");      // typing inside does not bubble to the row
    expect(screen.queryByRole("dialog", { name: /Opportunity: Fleet deal/ })).toBeNull();
  });
});
