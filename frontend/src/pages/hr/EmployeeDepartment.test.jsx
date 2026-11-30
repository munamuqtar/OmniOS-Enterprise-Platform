import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import EmployeeFormModal from "./EmployeeFormModal";
import EmployeesPage from "./EmployeesPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const hr = { username: "hr", roles: ["hr"], access: ["hr"], branches: [{ id: "b1", name: "Mogadishu" }] };
const wrap = (ui) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AuthContext.Provider value={{ user: hr, hasRole: makeHasRole(hr), isSuperAdmin: false }}>
      <MemoryRouter>{ui}</MemoryRouter>
    </AuthContext.Provider>
  </QueryClientProvider>
);

describe("Employee department", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockResolvedValue({ data: { results: [], count: 0 } });
    api.post.mockResolvedValue({ data: { id: "e1", full_name: "Sagal Warsame" } });
  });

  it("HR must pick Sales, Finance, Project, HR or Other, and it is sent with the new employee", async () => {
    wrap(<EmployeeFormModal onClose={() => {}} onSaved={() => {}} />);
    const select = screen.getByLabelText(/^Department/);
    expect([...select.options].map((o) => o.textContent)).toEqual(["— select —", "Sales", "Finance", "Project", "HR", "Other"]);
    await userEvent.type(screen.getByLabelText(/^Full name/), "Sagal Warsame");
    await userEvent.type(screen.getByLabelText(/^Email/), "sagal@x.test");
    await userEvent.type(screen.getByLabelText(/^Username/), "sagal");
    await userEvent.type(screen.getByLabelText(/^Initial password/), "Str0ng!Passw0rd");
    await userEvent.click(screen.getByRole("button", { name: "Create employee and login" }));
    expect(await screen.findByText("Pick the employee's department.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.selectOptions(select, "sales");
    await userEvent.click(screen.getByRole("button", { name: "Create employee and login" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/employees/", expect.objectContaining({
      work_department: "sales", username: "sagal", branch: "b1" })));
  });

  it("the employee list filters by department on the server", async () => {
    wrap(<EmployeesPage />);
    const filters = await screen.findByLabelText("Department");
    await userEvent.selectOptions(filters, "project");
    await waitFor(() => expect(api.get).toHaveBeenLastCalledWith("/employees/", { params: { page: 1, work_department: "project" } }));
    expect(within(filters).getAllByRole("option").map((o) => o.textContent)).toContain("Finance");
  });

  it("has no Org. unit field when creating or editing, and does not send or clear it", async () => {
    wrap(<EmployeeFormModal onClose={() => {}} onSaved={() => {}} />);
    expect(screen.queryByLabelText(/Org\. unit/)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/^Full name/), "Sagal Warsame");
    await userEvent.type(screen.getByLabelText(/^Email/), "sagal@x.test");
    await userEvent.selectOptions(screen.getByLabelText(/^Department/), "hr");
    await userEvent.type(screen.getByLabelText(/^Username/), "sagal");
    await userEvent.type(screen.getByLabelText(/^Initial password/), "Str0ng!Passw0rd");
    await userEvent.click(screen.getByRole("button", { name: "Create employee and login" }));
    await waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1]).not.toHaveProperty("department");
  });

  it("editing an employee with an org. unit neither shows it nor sends it, so the server keeps it", async () => {
    api.put.mockResolvedValue({ data: { id: "e1" } });
    const employee = { id: "e1", first_name: "Ali", last_name: "Hassan", email: "a@x.test", department: "u1", department_name: "Engineering",
                       work_department: "project", branch: "b1", hire_date: "2025-01-01", status: "active", user: "u9",
                       work_start: "08:00:00", work_end: "16:00:00", hours_per_day: "8", working_days: [0, 1, 2, 3, 4] };
    wrap(<EmployeeFormModal employee={employee} onClose={() => {}} onSaved={() => {}} />);
    expect(screen.queryByLabelText(/Org\. unit/)).not.toBeInTheDocument();
    expect(screen.queryByText("Engineering")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save employee" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    expect(api.put.mock.calls[0][1]).not.toHaveProperty("department");
  });

  it("the employee list has no Org. unit column or filter", async () => {
    api.get.mockResolvedValue({ data: { count: 1, results: [{ id: "e1", employee_number: "E1", first_name: "Ali", last_name: "Hassan",
      department_name: "Engineering", work_department: "project", work_department_label: "Project", status: "active" }] } });
    wrap(<EmployeesPage />);
    await screen.findByText("Ali Hassan");
    expect(screen.queryByRole("columnheader", { name: "Org. unit" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Org. unit")).not.toBeInTheDocument();
    expect(screen.queryByText("Engineering")).not.toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Department" })).toBeInTheDocument();
  });
});
