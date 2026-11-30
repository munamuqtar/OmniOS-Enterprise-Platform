import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import EmployeeFormModal from "./EmployeeFormModal";
import EmployeeDetailPage from "./EmployeeDetailPage";
import UsersPage from "../settings/UsersPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const hr = { id: "hr1", username: "hr", roles: ["hr"], access: ["hr"], branches: [{ id: "b1", name: "Mogadishu" }] };
const admin = { id: "me", username: "admin", roles: ["super_admin"], access: ["super_admin"], branches: [] };
const EMP = { id: "e1", first_name: "Ali", last_name: "Hassan", full_name: "Ali Hassan", email: "a@x.test", user: "u9",
              user_name: "ali", account_active: true, work_department: "project", work_department_label: "Project",
              branch: "b1", branch_name: "Mogadishu", hire_date: "2025-01-01", status: "active",
              work_start: "08:00:00", work_end: "16:00:00", hours_per_day: "8", working_days: [0, 1, 2, 3, 4] };
const ROLES = ["employee", "finance", "hr", "project_manager", "sales_manager", "super_admin"].map((code) => ({ code, name: code }));

function wrap(ui, user = hr, path = "/") {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: user.roles.includes("super_admin") }}>
        <MemoryRouter initialEntries={[path]}>
          <Routes><Route path="/hr/employees/:id" element={ui} /><Route path="*" element={ui} /></Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

const hintOf = (input) => document.getElementById(input.getAttribute("aria-describedby")?.split(" ")[0] ?? "")?.textContent
  ?? input.closest(".field")?.textContent;

describe("Employee passwords: at least 3 characters", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url) => ({ data: url === "/employees/e1/" ? EMP : url === "/roles/" ? { results: ROLES }
      : url === "/branches/" ? { results: [{ id: "b1", name: "Mogadishu" }] } : url.includes("balance") ? {} : { results: [], count: 0 } }));
    api.post.mockResolvedValue({ data: { id: "e2", full_name: "Sagal Warsame" } });
  });

  it("the new employee form says 'Minimum 3 characters', with no 8- or 12-character rule, and sends 123", async () => {
    wrap(<EmployeeFormModal onClose={() => {}} onSaved={() => {}} />);
    const pw = screen.getByLabelText(/^Initial password/);
    expect(hintOf(pw)).toContain("Minimum 3 characters");
    expect(document.body.textContent).not.toMatch(/(8|10|12) characters/);
    await userEvent.type(screen.getByLabelText(/^Full name/), "Sagal Warsame");
    await userEvent.type(screen.getByLabelText(/^Email/), "sagal@x.test");
    await userEvent.selectOptions(screen.getByLabelText(/^Department/), "sales");
    await userEvent.type(screen.getByLabelText(/^Username/), "sagal");
    await userEvent.type(pw, "12");
    await userEvent.click(screen.getByRole("button", { name: "Create employee and login" }));
    expect(await screen.findByText("Use at least 3 characters.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.type(pw, "3");
    await userEvent.click(screen.getByRole("button", { name: "Create employee and login" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/employees/", expect.objectContaining({ password: "123" })));
    expect(await screen.findByLabelText("Login details")).toHaveTextContent("Password: 123");
  });

  it("shows the server's field error for a too-short password", async () => {
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { password: ["Use at least 3 characters."] } } } });
    wrap(<EmployeeFormModal onClose={() => {}} onSaved={() => {}} />);
    await userEvent.type(screen.getByLabelText(/^Full name/), "Sagal Warsame");
    await userEvent.type(screen.getByLabelText(/^Email/), "sagal@x.test");
    await userEvent.selectOptions(screen.getByLabelText(/^Department/), "sales");
    await userEvent.type(screen.getByLabelText(/^Username/), "sagal");
    await userEvent.type(screen.getByLabelText(/^Initial password/), "abc");
    await userEvent.click(screen.getByRole("button", { name: "Create employee and login" }));
    expect(await screen.findAllByText("Use at least 3 characters.")).not.toHaveLength(0);
  });

  it("HR resets an employee's password to 123; 12 is stopped with a field error", async () => {
    api.post.mockResolvedValue({ data: {} });
    wrap(<EmployeeDetailPage />, hr, "/hr/employees/e1");
    await userEvent.click(await screen.findByRole("button", { name: "Reset password" }));
    const dlg = within(screen.getByRole("dialog"));
    const pw = dlg.getByLabelText(/^New password/);
    expect(hintOf(pw)).toContain("Minimum 3 characters");
    await userEvent.type(pw, "12");
    await userEvent.click(dlg.getByRole("button", { name: "Reset password" }));
    expect(await dlg.findByText("Use at least 3 characters.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.type(pw, "3");
    await userEvent.click(dlg.getByRole("button", { name: "Reset password" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/employees/e1/reset-password/", { password: "123" }));
  });

  it("the Users form shows the 3-character hint only for the Employee role; other roles keep the strong rule", async () => {
    wrap(<UsersPage />, admin);
    await userEvent.click(await screen.findByRole("button", { name: "New user" }));
    const dlg = within(screen.getByRole("dialog"));
    const pw = dlg.getByLabelText(/^Password/);
    const role = await dlg.findByLabelText(/^Role/);
    await waitFor(() => expect(role.options.length).toBeGreaterThan(1));
    await userEvent.selectOptions(role, "finance");
    expect(hintOf(pw)).not.toContain("Minimum 3 characters");
    expect(hintOf(pw)).toMatch(/not a common password/);
    await userEvent.selectOptions(role, "employee");
    expect(hintOf(pw)).toContain("Minimum 3 characters");
  });
});
