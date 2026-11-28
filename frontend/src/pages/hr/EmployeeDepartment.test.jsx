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
});
