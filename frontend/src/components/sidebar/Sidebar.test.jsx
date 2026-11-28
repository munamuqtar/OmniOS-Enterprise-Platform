import { describe, it, expect } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";

function renderFor(roles, path = "/") {
  const user = { username: "u", first_name: "Test", roles, branches: [] };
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
  it("shows an employee exactly their self-service menu", () => {
    renderFor(["employee"]);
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
  it("shows Sales the CRM and the Sales menu", () => {
    renderFor(["sales"]);
    expect(linksIn("CRM")).toEqual(["Leads", "Opportunities"]);
    expect(linksIn("Sales")).toEqual(["Quotations", "Orders", "Customers"]);
    ["Invoices", "Payments", "Projects", "Taxes", "Employees", "My payslips"].forEach((n) => expect(shows(n)).toBe(false));
  });
  it("shows finance orders to invoice, invoices and payments", () => {
    renderFor(["finance"]);
    expect(linksIn("Finance")).toEqual(["Orders", "Invoices", "Payments", "Expenses", "Payroll"]);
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