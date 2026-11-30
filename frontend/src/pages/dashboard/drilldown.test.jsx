import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../../services/api/client";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { EXTRA_ROUTES, SCREENS } from "../../app/screens";
import DashboardPage from "./DashboardPage";
import { cardLink } from "./drilldown";
// Real responses of the dashboard API on the demo data (backend apps/reports/drilldown.py builds the links).
import FIXTURES from "../../test/fixtures/dashboards.json";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn() }, unwrap: (res) => res.data }));

const DATE = /^\d{4}-\d{2}-\d{2}$/;
// Where every card must lead: the page and the exact list filters ("<date>" = any ISO date, it is "today").
const EXPECTED = {
  "admin:executive": {
    total_employees: ["/hr/employees", {}],
    total_branches: ["/settings/branches", {}],
    total_clients: ["/sales/customers", {}],
    total_leads: ["/crm/leads", {}],
    total_opportunities: ["/crm/opportunities", { view: "list" }],
    active_projects: ["/projects", { status: "active" }],
    pending_quotations: ["/sales/quotations", { status: "pending_approval" }],
    total_invoices: ["/finance/invoices", { status__in: "draft,issued,partially_paid,paid,overdue" }],
    outstanding_balance: ["/finance/invoices", { status__in: "issued,partially_paid,overdue" }],
    payments_received: ["/finance/payments", { status__in: "confirmed,reconciled" }],
  },
  "hr:hr": {
    headcount: ["/hr/employees", { status__in: "active,on_leave" }],
    present_today: ["/hr/employees", { present_on: "<date>" }],
    on_leave_today: ["/hr/time-off", { status: "approved", active_on: "<date>" }],
    pending_time_off: ["/hr/time-off", { status: "pending" }],
    pending_expenses: ["/hr/expenses", { status: "submitted", project__isnull: "true" }],
    total_employees: ["/hr/employees", {}],
    active_employees: ["/hr/employees", { status: "active" }],
    recruitment_applications: ["/hr/recruitment", { tab: "pipeline" }],
    hired_candidates: ["/hr/recruitment", { tab: "pipeline", stage: "hired" }],
  },
  "sales_manager:sales": {
    leads: ["/crm/leads", {}],
    qualified_leads: ["/crm/leads", { status: "qualified" }],
    opportunities: ["/crm/opportunities", { view: "list" }],
    approved_opportunities: ["/crm/opportunities", { view: "list", stage: "approved" }],
    lost_opportunities: ["/crm/opportunities", { view: "list", stage: "lost" }],
    pipeline_value: ["/crm/opportunities", { view: "list", stage__in: "new,qualified,proposition" }],
    quotations: ["/sales/quotations", {}],
    pending_approvals: ["/sales/quotations", { status: "pending_approval" }],
    confirmed_orders: ["/sales/orders", {}],
    orders_value: ["/sales/orders", {}],
    my_activities_due_today: ["/crm/opportunities", { view: "list", activity_due: "today", activity_mine: "true" }],
    my_activities_overdue: ["/crm/opportunities", { view: "list", activity_due: "overdue", activity_mine: "true" }],
    quotations_to_confirm: ["/sales/quotations", { to_confirm: "true" }],
  },
  "pm:projects": {
    active_projects: ["/projects", { managed_by_me: "true", status: "active" }],
    completed_projects: ["/projects", { managed_by_me: "true", status: "completed" }],
    projects_to_plan: ["/projects", { status: "to_plan" }],
    total_tasks: ["/tasks", { managed_by_me: "true", parent__isnull: "true" }],
    tasks_to_do: ["/tasks", { managed_by_me: "true", parent__isnull: "true", status: "todo" }],
    tasks_in_progress: ["/tasks", { managed_by_me: "true", parent__isnull: "true", status: "in_progress" }],
    tasks_in_review: ["/tasks", { managed_by_me: "true", parent__isnull: "true", status: "review" }],
    tasks_done: ["/tasks", { managed_by_me: "true", parent__isnull: "true", status: "completed" }],
    overdue_tasks: ["/tasks", { managed_by_me: "true", overdue: "true" }],
    pending_timesheets: ["/timesheets", { managed_by_me: "true", status: "submitted" }],
    approved_timesheets: ["/timesheets", { managed_by_me: "true", status: "approved" }],
    approved_hours: ["/timesheets", { managed_by_me: "true", status: "approved" }],
  },
  "finance:finance": {
    orders_to_invoice: ["/finance/orders", { status: "to_invoice" }],
    orders_to_invoice_value: ["/finance/orders", { status: "to_invoice" }],
    total_invoices: ["/finance/invoices", { status__in: "draft,issued,partially_paid,paid,overdue" }],
    unpaid_invoices: ["/finance/invoices", { status__in: "issued,partially_paid,paid,overdue", payment_status: "unpaid" }],
    unpaid_amount: ["/finance/invoices", { status__in: "issued,partially_paid,paid,overdue", payment_status: "unpaid" }],
    partial_invoices: ["/finance/invoices", { status__in: "issued,partially_paid,paid,overdue", payment_status: "partial" }],
    partial_balance: ["/finance/invoices", { status__in: "issued,partially_paid,paid,overdue", payment_status: "partial" }],
    paid_invoices: ["/finance/invoices", { status__in: "issued,partially_paid,paid,overdue", payment_status: "paid" }],
    paid_amount: ["/finance/invoices", { status__in: "issued,partially_paid,paid,overdue", payment_status: "paid" }],
    overdue_invoices: ["/finance/invoices", { status: "overdue" }],
    outstanding_balance: ["/finance/invoices", { status__in: "issued,partially_paid,overdue" }],
    overdue_balance: ["/finance/invoices", { status: "overdue" }],
    payments_received: ["/finance/payments", { status__in: "confirmed,reconciled" }],
  },
  "employee:me": {
    open_tasks: ["/my/tasks", { mine: "true", status__in: "todo,in_progress,review" }],
    overdue_tasks: ["/my/tasks", { mine: "true", overdue: "true" }],
    pending_expenses: ["/me/expenses", { mine: "true", status: "submitted" }],
  },
};
EXPECTED["finance_clerk:finance"] = EXPECTED["finance:finance"];
EXPECTED["sales:sales"] = Object.fromEntries(Object.entries(EXPECTED["sales_manager:sales"]).filter(([k]) => k !== "quotations_to_confirm"));

const USERS = {
  admin: { roles: ["super_admin"] },
  hr: { roles: ["hr"] },
  sales_manager: { roles: ["sales_manager"], access: ["sales_manager", "sales"] },
  sales: { roles: ["employee"], access: ["employee", "sales"], work_department: "sales" },
  pm: { roles: ["project_manager"] },
  finance: { roles: ["finance"] },
  finance_clerk: { roles: ["employee"], access: ["employee", "finance_team"], work_department: "finance" },
  employee: { roles: ["employee"], access: ["employee", "project_team"], work_department: "project" },
};
const BRANCH = FIXTURES._branch;

let fixture;
function setup(key) {
  const [who] = key.split(":");
  fixture = FIXTURES[key];
  const user = { username: who, first_name: who, branches: [BRANCH], ...USERS[who] };
  user.access ??= user.roles;
  api.get.mockImplementation(async (url, cfg) => {
    if (url === "/branches/") return { data: { results: [BRANCH, { id: "other", name: "Other" }] } };
    if (url.startsWith("/dashboard/")) {
      return { data: cfg?.params?.branch ? FIXTURES["admin:executive:branch"] : fixture };
    }
    throw new Error(`unexpected ${url}`);
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: user.roles.includes("super_admin") }}>
        <MemoryRouter><DashboardPage /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

const card = (kpi) => document.querySelector(`[data-kpi="${kpi}"]`);
const parse = (href) => { const u = new URL(href, "http://x"); return [u.pathname, Object.fromEntries(u.searchParams)]; };
const routeExists = (path) => [...SCREENS, ...EXTRA_ROUTES].some((r) => r.path === path);

describe("Dashboard cards link to the matching filtered list", () => {
  beforeEach(() => vi.clearAllMocks());

  Object.entries(EXPECTED).forEach(([key, expected]) => {
    it(`${key}: every count and total card is a link to the right page and filters`, async () => {
      setup(key);
      await waitFor(() => expect(card(Object.keys(fixture.kpis)[0])).toBeInTheDocument());
      const banks = Object.keys(fixture.kpis).filter((k) => k.startsWith("bank_"));
      expect(banks.length > 0, "bank cards").toBe(key === "finance:finance");      // Finance role only, never employees
      const people = Object.keys(fixture.kpis).filter((k) => k.startsWith("employee_"));
      expect(people.length > 0, "employee cards").toBe(key === "pm:projects");
      people.forEach((k) => expect(card(k)).toHaveTextContent(fixture.labels[k]));    // "Open tasks · Hodan Ali"
      const withBanks = { ...expected,
        ...Object.fromEntries(banks.map((k) => [k, ["/finance/accounts", { id: fixture.drilldown[k].params.id }]])),
        ...Object.fromEntries(people.map((k) => [k, ["/tasks", { managed_by_me: "true", status__in: "todo,in_progress,review",
                                                                 assigned_employee: fixture.drilldown[k].params.assigned_employee }]])) };
      banks.forEach((k) => expect(card(k)).toHaveTextContent(fixture.labels[k]));     // "My Bank", "Salaam Bank"
      Object.keys(fixture.kpis).forEach((kpi) => {
        const el = card(kpi);
        if (!(kpi in withBanks)) {                                     // hours and leave balances: plain figures
          expect(el.tagName, kpi).toBe("DIV");
          return;
        }
        expect(el.tagName, kpi).toBe("A");
        const [path, query] = parse(el.getAttribute("href"));
        const [wantPath, wantQuery] = withBanks[kpi];
        expect(path, kpi).toBe(wantPath);
        expect(routeExists(path), `${path} is a route`).toBe(true);
        expect(Object.keys(query).sort(), kpi).toEqual(Object.keys(wantQuery).sort());
        Object.entries(wantQuery).forEach(([k, v]) => (v === "<date>" ? expect(query[k]).toMatch(DATE) : expect(query[k], `${kpi}.${k}`).toBe(v)));
        const spec = fixture.drilldown[kpi];
        if (!spec.total) expect(el).toHaveAccessibleName(`View ${fixture.kpis[kpi].toLocaleString("en-US")} ${spec.noun}`);
        else expect(el.getAttribute("aria-label")).toMatch(new RegExp(`^View ${spec.noun}, `));
      });
    });
  });

  it("names a card by its count, for example 'View 23 employees', and it is reachable with the keyboard", async () => {
    setup("admin:executive");
    const link = await screen.findByRole("link", { name: `View ${FIXTURES["admin:executive"].kpis.total_employees} employees` });
    expect(link).toHaveAttribute("href", "/hr/employees");
    await userEvent.tab();
    let guard = 0;
    while (document.activeElement !== link && guard++ < 40) await userEvent.tab();
    expect(document.activeElement).toBe(link);
    expect(link).toHaveClass("kpi-link");
  });

  it("carries the dashboard's branch into every link", async () => {
    setup("admin:executive");
    await screen.findByRole("link", { name: /employees/ });
    await userEvent.selectOptions(await screen.findByLabelText("Branch"), BRANCH.id);
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/dashboard/executive/", { params: { branch: BRANCH.id } }));
    await waitFor(() => expect(parse(card("total_employees").getAttribute("href"))[1].branch).toBe(BRANCH.id));
    Object.keys(EXPECTED["admin:executive"]).forEach((kpi) =>
      expect(parse(card(kpi).getAttribute("href"))[1].branch, kpi).toBe(BRANCH.id));
  });
});

describe("cardLink", () => {
  const spec = { path: "/settings/branches", params: { branch: "b1" }, view: {}, noun: "branches", total: null };
  it("is not a link when the user may not open the target page", () => {
    const hr = makeHasRole({ roles: ["hr"], access: ["hr"] });
    expect(cardLink(spec, 3, "Total Branches", hr)).toBeNull();                  // Settings is Super Admin only
    expect(cardLink({ ...spec, path: "/finance/payments" }, 3, "x", hr)).toBeNull();
    expect(cardLink({ ...spec, path: "/hr/employees" }, 3, "x", hr)).not.toBeNull();
  });
  it("has no link without a spec or for an unknown page", () => {
    const admin = makeHasRole({ roles: ["super_admin"] });
    expect(cardLink(undefined, 3, "x", admin)).toBeNull();
    expect(cardLink({ ...spec, path: "/nowhere" }, 3, "x", admin)).toBeNull();
  });
  it("puts page state first, then the filters, and describes money cards by their total", () => {
    const admin = makeHasRole({ roles: ["super_admin"] });
    const l = cardLink({ path: "/crm/opportunities", view: { view: "list" }, params: { stage__in: "new,qualified" },
                         noun: "open opportunities", total: "expected_revenue" }, "24000", "Pipeline Value", admin);
    expect(l.to).toBe("/crm/opportunities?view=list&stage__in=new%2Cqualified");
    expect(l.ariaLabel).toBe("View open opportunities, pipeline value 24,000");
  });
});

describe("the fixtures stay in step with the server", () => {
  it("has a link for every card except hours and leave balances", () => {
    Object.entries(FIXTURES).filter(([k]) => !k.startsWith("_")).forEach(([key, d]) => {
      const missing = Object.keys(d.kpis).filter((k) => !(k in d.drilldown));
      expect(missing.every((k) => /hours_this_week|leave_remaining/.test(k)), `${key}: ${missing}`).toBe(true);
    });
  });
});
