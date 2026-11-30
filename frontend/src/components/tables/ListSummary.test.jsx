import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { api } from "../../services/api/client";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import InvoicesPage from "../../pages/finance/InvoicesPage";
import TimeOffPage from "../../pages/hr/TimeOffPage";
import { describeFilters } from "../../utils/filters";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn() }, unwrap: (res) => res.data }));

const BRANCH = { id: "b0d236ca-015d-4758-b64d-8e0b3de29f69", name: "Mogadishu" };
const listCalls = (endpoint) => api.get.mock.calls.filter(([u]) => u === endpoint).map(([, cfg]) => cfg.params);

function Where() {
  const { pathname, search } = useLocation();
  return <div data-testid="where">{pathname}{search}</div>;
}

function open(url, element, roles = ["finance"]) {
  const user = { username: "u", roles, access: roles, branches: [BRANCH, { id: "x", name: "Other" }] };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter initialEntries={[url]}>
          <Routes><Route path="*" element={<>{element}<Where /></>} /></Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("A list opened from a dashboard card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url, cfg) => {
      if (url === "/invoices/summary/" || url === "/time-off/balance/") return { data: [] };
      const filtered = Object.keys(cfg?.params ?? {}).some((k) => k !== "page");
      return { data: { count: filtered ? 2 : 3, next: null, previous: null, results: [],
                       totals: { total: [{ currency: "USD", amount: "6000.00" }], balance: [{ currency: "USD", amount: "5517.00" }] } } };
    });
  });

  it("sends the card's filters to the API and shows the count, the filters and the list total", async () => {
    open(`/finance/invoices?status__in=issued,partially_paid,overdue&branch=${BRANCH.id}`, <InvoicesPage />);
    await waitFor(() => expect(listCalls("/invoices/")).toContainEqual(
      { page: 1, status__in: "issued,partially_paid,overdue", branch: BRANCH.id }));
    const summary = await screen.findByRole("status");
    await waitFor(() => expect(summary).toHaveTextContent("2 invoices"));
    expect(summary).toHaveTextContent("Status: Issued, Partially Paid, Overdue");
    expect(summary).toHaveTextContent("Branch: Mogadishu");
    expect(screen.getByLabelText("Totals of the filtered list")).toHaveTextContent("Balance due USD 5,517.00");
    expect(screen.getByRole("link", { name: "Clear filters" })).toHaveAttribute("href", "/finance/invoices");
  });

  it("clears the filters with one click and lists everything again", async () => {
    open("/finance/invoices?status=overdue", <InvoicesPage />);
    await userEvent.click(await screen.findByRole("link", { name: "Clear filters" }));
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/finance\/invoices$/);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("3 invoices"));
    expect(listCalls("/invoices/").at(-1)).toEqual({ page: 1 });
    expect(screen.queryByRole("link", { name: "Clear filters" })).not.toBeInTheDocument();
  });

  it("writes a filter chosen on the page into the address", async () => {
    open("/finance/invoices", <InvoicesPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Status"), "paid");
    expect(screen.getByTestId("where")).toHaveTextContent("/finance/invoices?status=paid");
    await waitFor(() => expect(listCalls("/invoices/").at(-1)).toEqual({ page: 1, status: "paid" }));
  });

  it("replaces the page's default filter with the card's (time off: pending by default, approved from the card)", async () => {
    open("/hr/time-off?status=approved&active_on=2026-11-30", <TimeOffPage />, ["hr"]);
    await waitFor(() => expect(listCalls("/time-off/")).toContainEqual({ page: 1, status: "approved", active_on: "2026-11-30" }));
    expect(listCalls("/time-off/").every((p) => p.status !== "pending")).toBe(true);
    expect(await screen.findByRole("status")).toHaveTextContent("Off on: Nov 30, 2026");
  });

  it("keeps the page's default filter when the URL names none", async () => {
    open("/hr/time-off", <TimeOffPage />, ["hr"]);
    await waitFor(() => expect(listCalls("/time-off/")).toContainEqual({ page: 1, status: "pending" }));
  });
});

describe("describeFilters", () => {
  it("reads every drill-down filter as a phrase", () => {
    const text = describeFilters({ mine: "true", managed_by_me: "true", to_confirm: "true", project__isnull: "true",
                                   stage__in: "new,qualified", due_before: "2026-11-30", work_department: "sales" },
                                 () => null).map((c) => c.text);
    expect(text).toEqual(["Mine only", "Projects I manage", "Waiting for my decision", "Not on a project",
                          "Stage: New, Qualified", "Due before: Nov 30, 2026", "Department: Sales"]);
  });
});
