import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import { todayIso } from "../../utils/format";
import InvoiceDetailPage from "./InvoiceDetailPage";
import InvoicesPage from "./InvoicesPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn() }, unwrap: (res) => res.data }));

const base = { id: "i1", invoice_number: "INV-1", branch: "b1", currency: "USD", total: "1000.00", client_name: "Cli", project: "p1",
               project_code: "P1", items: [], subtotal: "1000", discount: "0", tax: "0", tax_rate: "0", issue_date: "2026-11-01",
               due_date: "2026-12-31", invoice_source: "order", order_number: "FO-1" };
const UNPAID = { ...base, status: "issued", payment_status: "unpaid", amount_paid: "0.00", balance: "1000.00" };
const PARTIAL = { ...base, status: "partially_paid", payment_status: "partial", amount_paid: "400.00", balance: "600.00" };
const PAID = { ...base, status: "paid", payment_status: "paid", amount_paid: "1000.00", balance: "0.00" };
const DRAFT = { ...base, status: "draft", payment_status: "unpaid", amount_paid: "0.00", balance: "1000.00" };
const finance = { id: "f1", username: "finance", roles: ["finance"], access: ["finance"], branches: [{ id: "b1" }] };
const sales = { id: "s1", username: "sm", roles: ["sales_manager"], access: ["sales_manager", "sales"], branches: [{ id: "b1" }] };

let current;
function setup(invoice, user = finance, path = "/finance/invoices/i1", ui = <InvoiceDetailPage />) {
  current = invoice;
  api.get.mockImplementation(async (url) => ({ data: url === "/invoices/i1/" ? current
    : url === "/invoices/" ? { count: 1, results: [current], totals: {} }
      : url === "/bank-accounts/selector/" ? [{ id: "k1", name: "My Bank" }] : [] }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter initialEntries={[path]}>
          <Routes><Route path="/finance/invoices/:id" element={ui} /><Route path="*" element={ui} /></Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Register payment", () => {
  beforeEach(() => vi.clearAllMocks());

  it.each([["Unpaid", UNPAID, true], ["Partial", PARTIAL, true], ["Paid", PAID, false], ["a draft", DRAFT, false]])(
    "the button shows for %s: %s", async (_, invoice, shown) => {
      setup(invoice);
      await screen.findByText("INV-1");
      expect(Boolean(screen.queryByRole("button", { name: "Register payment" }))).toBe(shown);
    });

  it("is not offered to roles that cannot record payments", async () => {
    setup(UNPAID, sales);
    await screen.findByText("INV-1");
    expect(screen.queryByRole("button", { name: "Register payment" })).toBeNull();
  });

  it("defaults to the remaining balance, today and Cash, and checks amount, date and bank", async () => {
    setup(PARTIAL);
    await userEvent.click(await screen.findByRole("button", { name: "Register payment" }));
    const dlg = within(screen.getByRole("dialog"));
    expect(dlg.getByLabelText(/^Amount/)).toHaveValue(600);
    expect(dlg.getByLabelText(/^Payment date/)).toHaveValue(todayIso());
    expect(dlg.getByLabelText(/^Method/)).toHaveValue("cash");
    expect(dlg.getByTestId("remaining")).toHaveTextContent("USD 600.00");
    fireEvent.change(dlg.getByLabelText(/^Amount/), { target: { value: "0" } });
    fireEvent.change(dlg.getByLabelText(/^Payment date/), { target: { value: todayIso(1) } });
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Register payment" }));
    expect(dlg.getByText("Amount must be greater than zero.")).toBeInTheDocument();
    expect(dlg.getByText("Payment date cannot be in the future.")).toBeInTheDocument();
    expect(dlg.getByText("Choose the bank account that received the money.")).toBeInTheDocument();
    fireEvent.change(dlg.getByLabelText(/^Amount/), { target: { value: "600.01" } });
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Register payment" }));
    expect(dlg.getByText(/Overpayments are not allowed/)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("after a full payment the badge shows Paid without a reload, with the success message", async () => {
    api.post.mockImplementation(async () => { current = PAID; return { data: { invoice: PAID, message: "Paid in full" } }; });
    setup(UNPAID);
    const header = await screen.findByText("INV-1");
    expect(within(header.parentElement).getByText("Unpaid")).toHaveClass("badge", "red");
    await userEvent.click(screen.getByRole("button", { name: "Register payment" }));
    const dlg = within(screen.getByRole("dialog"));
    await waitFor(() => expect(dlg.getByLabelText(/^Bank account/).options.length).toBe(2));
    await userEvent.selectOptions(dlg.getByLabelText(/^Bank account/), "k1");
    await userEvent.dblClick(dlg.getByRole("button", { name: "Register payment" }));        // a double click
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/invoices/i1/register-payment/", expect.objectContaining(
      { amount: "1000.00", method: "cash", bank_account: "k1", payment_date: todayIso(), reference: "", notes: "", idempotency_key: expect.any(String) })));
    expect(await screen.findByRole("status")).toHaveTextContent("Payment registered. Paid in full");
    expect(api.post).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(within(screen.getByText("INV-1").parentElement).getAllByText("Paid").find((e) => e.classList.contains("badge"))).toHaveClass("green"));
    expect(screen.queryByRole("button", { name: "Register payment" })).toBeNull();
    expect(api.get.mock.calls.filter(([u]) => u === "/invoices/i1/").length).toBeGreaterThan(1);     // refetched, not reloaded
  });

  it("a partial payment says what remains; Pay in full on the list row pre-fills the balance", async () => {
    api.post.mockImplementation(async () => ({ data: { invoice: PARTIAL, message: "Partial: 600.00 USD remaining" } }));
    setup(UNPAID, finance, "/finance/invoices", <InvoicesPage />);
    const row = (await screen.findByText("INV-1")).closest("tr");
    await userEvent.click(within(row).getByRole("button", { name: "Pay INV-1 in full" }));
    const dlg = within(screen.getByRole("dialog"));
    expect(dlg.getByLabelText(/^Amount/)).toHaveValue(1000);
    fireEvent.change(dlg.getByLabelText(/^Amount/), { target: { value: "400" } });
    await waitFor(() => expect(dlg.getByLabelText(/^Bank account/).options.length).toBe(2));
    await userEvent.selectOptions(dlg.getByLabelText(/^Bank account/), "k1");
    await userEvent.click(dlg.getByRole("button", { name: "Register payment" }));
    expect(await screen.findByText("INV-1: Partial: 600.00 USD remaining")).toBeInTheDocument();
  });

  it("the list offers Pay in full only on Unpaid and Partial rows", async () => {
    setup(PAID, finance, "/finance/invoices", <InvoicesPage />);
    await screen.findByText("INV-1");
    expect(screen.queryByRole("button", { name: /in full/ })).toBeNull();
  });
});
