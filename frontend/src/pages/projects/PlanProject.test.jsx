import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import ProjectDetailPage from "./ProjectDetailPage";
import HandoversPage from "./HandoversPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const pm = { id: "pm1", username: "pm", roles: ["project_manager"], access: ["project_manager"], branches: [{ id: "b1", name: "Mogadishu" }] };
const toPlan = { id: "p1", project_code: "PRJ-1", name: "Customer portal", client_name: "Energy", branch: "b1", status: "to_plan",
                 start_date: null, end_date: null, planning_notes: "", needs_planning: true, manager: "pm1", manager_name: "pm",
                 progress: 0, task_count: 0, completed_count: 0, sales_order: { order_number: "SO-1", quote_number: "Q-1", currency: "USD" } };

function setup(ui, path = "/projects/p1", project = toPlan) {
  api.get.mockImplementation(async (url) => ({ data: url === "/projects/p1/" ? project
    : url === "/projects/handovers/" ? [project]
      : url.endsWith("/report/") ? { members: 0, tasks_total: 0, overdue_tasks: 0, tasks_by_status: {} }
        : url === "/lookups/users/" ? [{ id: "pm1", name: "Pat Manager" }] : { results: [], count: 0 } }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user: pm, hasRole: makeHasRole(pm), isSuperAdmin: false }}>
        <MemoryRouter initialEntries={[path]}><Routes><Route path="/projects/:id" element={ui} /><Route path="*" element={ui} /></Routes></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Planning a handed-over project", () => {
  beforeEach(() => { vi.clearAllMocks(); api.post.mockResolvedValue({ data: { ...toPlan, status: "planned", needs_planning: false } }); });

  it("shows the banner, hides New task, and the Plan project form sends both dates, manager and notes", async () => {
    setup(<ProjectDetailPage />);
    expect(await screen.findByText("Set the planned start and end dates to begin.")).toBeInTheDocument();
    expect(screen.getAllByText("Not planned yet")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "New task" })).toBeNull();
    await userEvent.click(screen.getAllByRole("button", { name: "Plan project" })[0]);
    const dlg = within(screen.getByRole("dialog"));
    await userEvent.click(screen.getByRole("button", { name: "Save plan" }));
    expect(dlg.getByText("Enter the planned start date.")).toBeInTheDocument();
    expect(dlg.getByText("Enter the planned end date.")).toBeInTheDocument();
    await userEvent.type(dlg.getByLabelText(/^Planned start/), "2026-12-10");
    await userEvent.type(dlg.getByLabelText(/^Planned end/), "2026-12-01");
    await userEvent.click(screen.getByRole("button", { name: "Save plan" }));
    expect(dlg.getByText("The planned end cannot be before the planned start.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.clear(dlg.getByLabelText(/^Planned end/));
    await userEvent.type(dlg.getByLabelText(/^Planned end/), "2027-03-31");
    await userEvent.type(dlg.getByLabelText(/^Notes/), "Kick-off on Monday");
    await userEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/projects/p1/plan/",
      { start_date: "2026-12-10", end_date: "2027-03-31", manager: "pm1", notes: "Kick-off on Monday" }));
  });

  it("shows the server's field errors in the form", async () => {
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { manager: ["Manager has no access to this branch."] } } } });
    setup(<ProjectDetailPage />);
    await userEvent.click((await screen.findAllByRole("button", { name: "Plan project" }))[0]);
    const dlg = within(screen.getByRole("dialog"));
    await userEvent.type(dlg.getByLabelText(/^Planned start/), "2026-12-10");
    await userEvent.type(dlg.getByLabelText(/^Planned end/), "2027-01-10");
    await userEvent.click(screen.getByRole("button", { name: "Save plan" }));
    expect(await dlg.findAllByText("Manager has no access to this branch.")).not.toHaveLength(0);
  });

  it("the hand-over list marks the project 'Needs planning'", async () => {
    setup(<HandoversPage />, "/projects/handovers");
    const row = (await screen.findByText("Customer portal")).closest("tr");
    expect(within(row).getByText("Needs planning")).toHaveClass("badge", "amber");
    expect(within(row).getByText("To Plan")).toBeInTheDocument();
  });
});
