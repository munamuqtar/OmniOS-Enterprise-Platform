import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import InvoicesPage from "./InvoicesPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn() }, unwrap: (res) => res.data }));

const row = (n, payment_status, total, paid, balance, status) => ({ id: `i${n}`, invoice_number: `INV-${n}`, client_name: "Cli",
  project_code: "P1", currency: "USD", total, amount_paid: paid, balance, status, payment_status, due_date: "2026-12-01" });
const ROWS = [row(1, "unpaid", "500.00", "0.00", "500.00", "issued"), row(2, "partial", "100.00", "40.00", "60.00", "partially_paid"),
              row(3, "paid", "80.00", "80.00", "0.00", "paid")];
const finance = { id: "f", username: "finance", roles: ["finance"], access: ["finance"], branches: [{ id: "b1", name: "Mogadishu" }] };

function Where() { const l = useLocation(); return <div data-testid="where">{l.pathname}{l.search}</div>; }

function setup(path = "/finance/invoices") {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user: finance, hasRole: makeHasRole(finance), isSuperAdmin: false }}>
        <MemoryRouter initialEntries={[path]}><Routes><Route path="*" element={<><InvoicesPage /><Where /></>} /></Routes></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Invoice payment status", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url, cfg) => {
      if (url !== "/invoices/") return { data: [] };
      const want = cfg?.params?.payment_status;
      const rows = want ? ROWS.filter((r) => r.payment_status === want) : ROWS;
      return { data: { count: rows.length, results: rows, totals: { total: [{ currency: "USD", amount: "680.00" }],
        amount_paid: [{ currency: "USD", amount: "120.00" }], balance: [{ currency: "USD", amount: "560.00" }] } } };
    });
  });

  it("shows coloured Unpaid, Partial and Paid badges, the paid amount and the balance", async () => {
    setup();
    const cells = async (n) => within((await screen.findByText(`INV-${n}`)).closest("tr"));
    const unpaid = await cells(1);
    expect(unpaid.getByText("Unpaid")).toHaveClass("badge", "red");
    const partial = await cells(2);
    expect(partial.getByText("Partial")).toHaveClass("badge", "amber");
    expect(partial.getByText("USD 40.00")).toBeInTheDocument();
    expect(partial.getByText("USD 60.00")).toBeInTheDocument();
    const paid = await cells(3);
    expect(paid.getAllByText("Paid").find((e) => e.classList.contains("badge"))).toHaveClass("green");
    expect(screen.getByRole("columnheader", { name: "Paid" })).toBeInTheDocument();
    expect(screen.getByLabelText("Totals of the filtered list")).toHaveTextContent("Paid USD 120.00");
  });

  it("filters by payment status on the server and keeps the filter in the address", async () => {
    setup();
    await screen.findByText("INV-1");
    await userEvent.selectOptions(screen.getByLabelText("Payment"), "partial");
    await waitFor(() => expect(api.get).toHaveBeenLastCalledWith("/invoices/", { params: { page: 1, payment_status: "partial" } }));
    expect(screen.getByTestId("where")).toHaveTextContent("payment_status=partial");
    await waitFor(() => expect(screen.queryByText("INV-1")).toBeNull());
    expect(screen.getByRole("status")).toHaveTextContent("Payment: Partial");
  });

  it("opens already filtered from a dashboard link", async () => {
    setup("/finance/invoices?status__in=issued,partially_paid,paid,overdue&payment_status=paid");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/invoices/", { params: { page: 1, status__in: "issued,partially_paid,paid,overdue", payment_status: "paid" } }));
    expect(await screen.findByText("INV-3")).toBeInTheDocument();
    expect(screen.queryByText("INV-1")).toBeNull();
  });
});
