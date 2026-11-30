import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import TaskFormModal from "./TaskFormModal";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const PROJECT = { id: "p1", name: "Portal", branch: "b1", start_date: "2026-12-01", end_date: "2027-03-31" };
const pm = { id: "pm1", username: "pm", roles: ["project_manager"], access: ["project_manager"], branches: [{ id: "b1" }] };

function setup(props = {}) {
  api.get.mockImplementation(async (url) => ({ data: url === "/project-stages/" ? { results: [{ id: "s1", name: "To do" }, { id: "s3", name: "Review" }] }
    : url === "/employees/" ? { results: [{ id: "e1", first_name: "Hodan", last_name: "Ali", employee_number: "E-1" }] } : {} }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user: pm, hasRole: makeHasRole(pm), isSuperAdmin: false }}>
        <MemoryRouter><TaskFormModal project={PROJECT} onClose={() => {}} {...props} /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
  return within(screen.getByRole("dialog"));
}

describe("Task form", () => {
  beforeEach(() => { vi.clearAllMocks(); api.post.mockResolvedValue({ data: { id: "t1" } }); });

  it("offers only Project employees of the branch as assignees and the project's stages", async () => {
    const dlg = setup();
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/employees/", { params: { branch: "b1", work_department: "project", status: "active", search: undefined } }));
    await waitFor(() => expect([...dlg.getByLabelText(/^Stage/).options].map((o) => o.textContent)).toEqual(["To do (default)", "To do", "Review"]));
    expect(dlg.getByLabelText(/^Deadline/)).toHaveAttribute("type", "datetime-local");
    expect(dlg.getByLabelText(/^Planned start/)).toHaveValue("2026-12-01");
  });

  it("checks title, deadline and hours before sending", async () => {
    const dlg = setup();
    await userEvent.click(screen.getByRole("button", { name: "Save task" }));
    expect(dlg.getByText("Enter the task title.")).toBeInTheDocument();
    expect(dlg.getByText("Enter the deadline (date and time).")).toBeInTheDocument();
    expect(dlg.getByText("Estimated hours must be greater than 0.")).toBeInTheDocument();
    await userEvent.type(dlg.getByLabelText(/^Title/), "Build API");
    fireEvent.change(dlg.getByLabelText(/^Deadline/), { target: { value: "2026-11-20T09:00" } });
    await userEvent.type(dlg.getByLabelText(/^Estimated hours/), "12");
    await userEvent.click(screen.getByRole("button", { name: "Save task" }));
    expect(dlg.getByText("The deadline cannot be before the task's planned start.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("a deadline after the project's end needs the PM's confirmation; the deadline is sent with its time", async () => {
    const dlg = setup({ stageId: "s3" });
    await userEvent.type(dlg.getByLabelText(/^Title/), "Go-live support");
    fireEvent.change(dlg.getByLabelText(/^Deadline/), { target: { value: "2027-04-02T14:30" } });
    await userEvent.type(dlg.getByLabelText(/^Estimated hours/), "6");
    await userEvent.click(screen.getByRole("button", { name: "Save task" }));
    expect(dlg.getByText(/after the project's planned end \(Mar 31, 2027\)/)).toBeInTheDocument();
    await userEvent.click(dlg.getByLabelText("Keep this deadline after the project's planned end"));
    await userEvent.click(screen.getByRole("button", { name: "Save task" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/tasks/", expect.objectContaining({
      project: "p1", title: "Go-live support", stage: "s3", deadline: new Date("2027-04-02T14:30").toISOString(),
      start_date: "2026-12-01", estimated_hours: "6", confirm_after_end: true })));
  });

  it("shows the server's field errors (assignee rule)", async () => {
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { assigned_employee: ["Only employees of the Project department can work on projects."] } } } });
    const dlg = setup();
    await userEvent.type(dlg.getByLabelText(/^Title/), "T");
    fireEvent.change(dlg.getByLabelText(/^Deadline/), { target: { value: "2026-12-10T10:00" } });
    await userEvent.type(dlg.getByLabelText(/^Estimated hours/), "2");
    await userEvent.click(screen.getByRole("button", { name: "Save task" }));
    expect(await dlg.findAllByText("Only employees of the Project department can work on projects.")).not.toHaveLength(0);
  });
});
