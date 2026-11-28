import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import UsersPage from "./UsersPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const ROLES = [["employee", "Employee"], ["finance", "Finance"], ["hr", "HR"], ["project_manager", "Project Manager"],
               ["sales_manager", "Sales Manager"], ["super_admin", "Super Admin"]].map(([code, name]) => ({ code, name }));

function setup() {
  const user = { id: "me", username: "admin", roles: ["super_admin"], access: ["super_admin"], branches: [] };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: true }}>
        <MemoryRouter><UsersPage /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

const dialog = () => within(screen.getByRole("dialog"));

async function openForm() {
  await userEvent.click(await screen.findByRole("button", { name: "New user" }));
  await userEvent.type(dialog().getByLabelText(/^Username/), "sagal");
  await userEvent.type(dialog().getByLabelText(/^Email/), "sagal@x.test");
  await userEvent.type(dialog().getByLabelText(/^Password/), "Str0ng!Passw0rd");
}

describe("Users form", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url) => ({ data: url === "/roles/" ? { results: ROLES }
      : url === "/branches/" ? { results: [{ id: "b1", name: "Mogadishu" }, { id: "b2", name: "Hargeisa" }] }
      : { results: [], count: 0 } }));
    api.post.mockResolvedValue({ data: { id: "u1" } });
  });

  it("offers exactly the six roles, in order", async () => {
    setup();
    await openForm();
    const select = dialog().getByLabelText(/^Role/);
    await waitFor(() => expect([...select.options].map((o) => o.textContent)).toEqual(
      ["— select —", "Super Admin", "HR", "Sales Manager", "Finance", "Project Manager", "Employee"]));
  });

  it("asks for a department and one branch only for an Employee, then sends them", async () => {
    setup();
    await openForm();
    expect(dialog().queryByLabelText(/^Department/)).toBeNull();
    await userEvent.selectOptions(await dialog().findByLabelText(/^Role/), "employee");
    expect(dialog().getByLabelText(/^Department/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save user" }));
    expect(await screen.findByText("Pick the employee's department.")).toBeInTheDocument();
    expect(screen.getByText("An employee belongs to exactly one branch.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.selectOptions(dialog().getByLabelText(/^Department/), "sales");
    await userEvent.click(dialog().getByLabelText("Mogadishu"));
    await userEvent.click(screen.getByRole("button", { name: "Save user" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users/", expect.objectContaining({
      username: "sagal", role_codes: ["employee"], work_department: "sales", branch_ids: ["b1"] })));
  });

  it("sends no department for the other roles", async () => {
    setup();
    await openForm();
    await userEvent.selectOptions(await dialog().findByLabelText(/^Role/), "finance");
    expect(dialog().queryByLabelText(/^Department/)).toBeNull();
    await userEvent.click(dialog().getByLabelText("Hargeisa"));
    await userEvent.click(screen.getByRole("button", { name: "Save user" }));
    await waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1]).toMatchObject({ role_codes: ["finance"] });
    expect(api.post.mock.calls[0][1]).not.toHaveProperty("work_department");
  });

  it("shows the server's role error on the Role field (403 with a field error)", async () => {
    api.post.mockRejectedValue({ response: { status: 403, data: { message: "You are not allowed to do this.",
      errors: { role_codes: ["HR can only create users with the Employee role."] } } } });
    setup();
    await openForm();
    await userEvent.selectOptions(await dialog().findByLabelText(/^Role/), "hr");
    await userEvent.click(dialog().getByLabelText("Mogadishu"));
    await userEvent.click(screen.getByRole("button", { name: "Save user" }));
    expect((await screen.findAllByText("HR can only create users with the Employee role.")).length).toBeGreaterThan(0);
  });
});
