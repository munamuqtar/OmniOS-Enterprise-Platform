import { describe, it, expect } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";

/** access mirrors the server: roles plus the work areas of an Employee's department. */
function renderFor(roles, path = "/", department = null) {
  const areas = { sales: ["sales"], project: ["project_team"], finance: ["finance_team"] }[department] ?? [];
  const access = [...roles, ...(roles.includes("sales_manager") ? ["sales"] : []), ...(roles.includes("employee") ? areas : [])];
  const user = { username: "u", first_name: "Test", roles, access, work_department: department, branches: [] };
  render(
    <AuthContext.Provider value={{ user, hasRole: makeHasRole(user) }}>
      <MemoryRouter initialEntries={[path]}><Sidebar open onNavigate={() => {}} /></MemoryRouter>
    </AuthContext.Provider>
  );
}
const shows = (name) => screen.queryAllByRole("link", { name }).length > 0;

const linksIn = (group) => {
  const btn = screen.queryByRole("button", { name: group });
  if (!btn) return [];
  return [...document.getElementById(btn.getAttribute("aria-controls")).querySelectorAll("a")].map((a) => a.textContent);
};

describe("role-based navigation", () => {
  it("shows a Project employee exactly their self-service menu", () => {
    renderFor(["employee"], "/", "project");
    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Dashboard", "My profile", "My tasks", "My timesheets", "My attendance", "My time off", "My expenses",
      "My payslips", "Notifications"]);
    expect(screen.queryAllByRole("button")).toHaveLength(0);              // no groups at all
  });
  it("shows HR its people screens in order", () => {
    renderFor(["hr"]);
    expect(linksIn("HR")).toEqual(["Employees", "Attendance", "Time off", "Expenses", "Payroll", "Recruitment"]);
    ["Timesheets", "Projects", "My attendance", "Invoices"].forEach((n) => expect(shows(n)).toBe(false));
  });
  it("shows a Sales employee CRM, Sales and the self-service menu, without project work", () => {
    renderFor(["employee"], "/", "sales");
    expect(linksIn("CRM")).toEqual(["Leads", "Opportunities"]);
    expect(linksIn("Sales")).toEqual(["Quotations", "Orders", "Customers"]);
    ["My attendance", "My time off", "My expenses", "My payslips"].forEach((n) => expect(shows(n)).toBe(true));
    ["My tasks", "My timesheets", "Invoices", "Projects", "Employees", "Taxes"].forEach((n) => expect(shows(n)).toBe(false));
  });
  it("shows a Finance employee invoices, payments and orders, but no Accounts and no CRM", () => {
    renderFor(["employee"], "/", "finance");
    expect(linksIn("Finance")).toEqual(["Invoices", "Payments", "Orders"]);       // no Accounts, Expenses or Payroll
    ["Leads", "Quotations", "My tasks", "Projects"].forEach((n) => expect(shows(n)).toBe(false));
    expect(shows("My payslips")).toBe(true);
  });
  it("shows a Project employee no CRM, Sales or Finance", () => {
    renderFor(["employee"], "/", "project");
    ["Leads", "Opportunities", "Quotations", "Customers", "Invoices", "Payments"].forEach((n) => expect(shows(n)).toBe(false));
  });
  it("shows the Sales Manager the CRM and the Sales menu", () => {
    renderFor(["sales_manager"]);
    expect(linksIn("CRM")).toEqual(["Leads", "Opportunities"]);
    expect(linksIn("Sales")).toEqual(["Quotations", "Orders", "Customers"]);
    ["Invoices", "Payments", "Projects", "Taxes", "Employees", "My payslips"].forEach((n) => expect(shows(n)).toBe(false));
  });
  it("shows finance orders to invoice, invoices and payments", () => {
    renderFor(["finance"]);
    expect(linksIn("Finance")).toEqual(["Accounts", "Invoices", "Payments", "Orders", "Expenses", "Payroll"]);
    ["Leads", "Recruitment", "Users", "Quotations", "Customers", "Projects"].forEach((n) => expect(shows(n)).toBe(false));
  });
  it("shows a project manager the hand-over list", () => {
    renderFor(["project_manager"]);
    expect(linksIn("Projects")).toEqual(["Projects", "Hand-overs", "Tasks", "Timesheets"]);
    expect(shows("Employees")).toBe(false);
    expect(shows("Invoices")).toBe(false);
  });
  it("shows Super Admin everything, including taxes", () => {
    renderFor(["super_admin"]);
    ["Users", "Payments", "Leads", "Recruitment", "Audit Logs", "Branches", "Organization", "Taxes", "Hand-overs", "Customers",
     "Attendance", "Payroll"].forEach((n) => expect(shows(n)).toBe(true));
    ["My attendance", "My payslips"].forEach((n) => expect(shows(n)).toBe(false));   // Super Admin has no employee menu
    expect(screen.getAllByRole("link", { name: "Orders" })).toHaveLength(2);    // Sales and Finance
  });
  it("combines screens for users with several roles", () => {
    renderFor(["hr", "sales"]);
    expect(shows("Recruitment") && shows("Leads")).toBe(true);
    expect(shows("Payments")).toBe(false);
  });
});

describe("dropdown groups", () => {
  it("opens and closes when the group is clicked", () => {
    renderFor(["super_admin"]);
    const hr = screen.getByRole("button", { name: "HR" });
    expect(hr).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(hr);
    expect(hr).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(hr);
    expect(hr).toHaveAttribute("aria-expanded", "false");
  });
  it("opens the group that contains the current page", () => {
    renderFor(["super_admin"], "/hr/recruitment");
    expect(screen.getByRole("button", { name: "HR" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Finance" })).toHaveAttribute("aria-expanded", "false");
  });
});