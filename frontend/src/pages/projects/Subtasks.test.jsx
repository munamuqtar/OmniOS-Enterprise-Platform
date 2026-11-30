import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import TaskDetailDialog from "./TaskDetailDialog";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() }, unwrap: (res) => res.data }));

const TASK = { id: "t1", project: "p1", title: "Build API", parent: null, stage_name: "In progress", assigned_employee: "e1",
               assignee_name: "Hodan Ali", start_date: "2026-12-01", deadline: "2026-12-20T14:00:00Z", estimated_hours: "20",
               logged_hours: "5", is_overdue: false, status: "in_progress", description: "" };
const SUBS = [
  { id: "s1", title: "Endpoints", status: "completed", assignee_user: "dev1", assignee_name: "Hodan Ali", deadline: "2026-12-10T10:00:00Z", estimated_hours: "4" },
  { id: "s2", title: "Docs", status: "todo", assignee_user: "dev2", assignee_name: "Ayaan Noor", deadline: "2026-12-12T10:00:00Z", estimated_hours: "2" },
];
const USERS = {
  pm: { id: "pm1", username: "pm", roles: ["project_manager"], access: ["project_manager"], branches: [{ id: "b1" }] },
  dev: { id: "dev1", username: "dev", roles: ["employee"], access: ["employee", "project_team"], branches: [{ id: "b1" }] },
};

function setup(who) {
  const user = USERS[who];
  api.get.mockImplementation(async (url) => ({ data: url === "/tasks/t1/" ? TASK : url === "/tasks/" ? { results: SUBS, count: 2 }
    : url === "/employees/" ? { results: [{ id: "e1", first_name: "Hodan", last_name: "Ali", employee_number: "E-1" }] } : {} }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter><TaskDetailDialog taskId="t1" branch="b1" canManage={who === "pm"} onEdit={() => {}} onClose={() => {}} /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Subtasks in the task detail", () => {
  beforeEach(() => { vi.clearAllMocks(); api.post.mockResolvedValue({ data: {} }); api.delete.mockResolvedValue({ data: {} }); });

  it("lists subtasks with progress; the PM ticks, adds (assignee defaults to the task's) and deletes", async () => {
    setup("pm");
    const list = await screen.findByRole("region", { name: "Subtasks" });
    await waitFor(() => expect(within(list).getByTestId("subtask-progress")).toHaveTextContent("1/2"));
    expect(api.get).toHaveBeenCalledWith("/tasks/", { params: { parent: "t1" } });
    await userEvent.click(within(list).getByLabelText("Done: Docs"));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/tasks/s2/done/", { done: true }));
    await userEvent.click(within(list).getByRole("button", { name: "+ Add subtask" }));
    const form = within(list).getByRole("form", { name: "New subtask" });
    await waitFor(() => expect(within(form).getByLabelText(/^Assignee/)).toHaveValue("e1"));
    await userEvent.type(within(form).getByLabelText(/^Subtask/), "Tests");
    fireEvent.change(within(form).getByLabelText(/^Deadline/), { target: { value: "2026-12-25T09:00" } });
    await userEvent.type(within(form).getByLabelText(/^Estimated hours/), "3");
    await userEvent.click(within(form).getByRole("button", { name: "Add subtask" }));
    expect(within(form).getByText(/cannot be after its task's deadline/)).toBeInTheDocument();
    fireEvent.change(within(form).getByLabelText(/^Deadline/), { target: { value: "2026-12-15T09:00" } });
    await userEvent.click(within(form).getByRole("button", { name: "Add subtask" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/tasks/", { parent: "t1", title: "Tests", assigned_employee: "e1",
      deadline: new Date("2026-12-15T09:00").toISOString(), estimated_hours: "3" }));
    await userEvent.click(within(list).getByRole("button", { name: "Delete Endpoints" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/tasks/s1/"));
  });

  it("the employee ticks only their own subtasks and cannot add, edit or delete", async () => {
    setup("dev");
    const list = await screen.findByRole("region", { name: "Subtasks" });
    await waitFor(() => expect(within(list).getByLabelText("Done: Endpoints")).toBeEnabled());
    expect(within(list).getByLabelText("Done: Docs")).toBeDisabled();
    expect(within(list).queryByRole("button", { name: "+ Add subtask" })).toBeNull();
    expect(within(list).queryByRole("button", { name: /Delete|Edit/ })).toBeNull();
    await userEvent.click(within(list).getByLabelText("Done: Endpoints"));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/tasks/s1/done/", { done: false }));
    expect(screen.getByText("5 h logged of 20 h estimated")).toBeInTheDocument();
  });
});
