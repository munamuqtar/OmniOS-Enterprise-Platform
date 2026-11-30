import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { canOpen } from "../../app/screens";
import { api } from "../../services/api/client";
import AccountsPage from "./AccountsPage";
import RecordPaymentDialog from "./RecordPaymentDialog";
import InvoiceDetailPage from "./InvoiceDetailPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const B1 = { id: "b1", name: "Mogadishu" };
const USERS = {
  admin: { id: "a", username: "admin", roles: ["super_admin"], access: ["super_admin"], branches: [] },
  finance: { id: "f", username: "finance", roles: ["finance"], access: ["finance"], branches: [B1] },
  clerk: { id: "c", username: "clerk", roles: ["employee"], access: ["employee", "finance_team"], work_department: "finance", branches: [B1] },
};
const ACCOUNTS = [
  { id: "k1", name: "My Bank", account_number: "MB-1", currency: "USD", branch: "b1", branch_name: "Mogadishu",
    opening_balance: "12500.00", received: "400.00", balance: "12900.00", active: true },
  { id: "k2", name: "Salaam Bank", account_number: "", currency: "USD", branch: "b1", branch_name: "Mogadishu",
    opening_balance: "4800.00", received: "2000.00", balance: "6800.00", active: true },
];
const INVOICE = { id: "i1", invoice_number: "INV-1", branch: "b1", currency: "USD", balance: "500.00", total: "500.00",
                  amount_paid: "0.00", status: "issued", payment_status: "unpaid", client_name: "Cli", project: "p1", project_code: "P1",
                  items: [], subtotal: "500", discount: "0", tax: "0", tax_rate: "0", issue_date: "2026-11-01", due_date: "2026-12-01",
                  invoice_source: "order", order_number: "FO-1" };

function wrap(ui, who, path = "/") {
  const user = USERS[who];
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: user.roles.includes("super_admin") }}>
        <MemoryRouter initialEntries={[path]}>
          <Routes><Route path="/finance/invoices/:id" element={ui} /><Route path="*" element={ui} /></Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Finance > Accounts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url) => ({ data: url === "/bank-accounts/"
      ? { count: 2, results: ACCOUNTS, totals: { balance: [{ currency: "USD", amount: "19700.00" }] } }
      : url === "/branches/" ? { results: [B1] } : { results: [] } }));
    api.post.mockResolvedValue({ data: { id: "k3" } });
  });

  it("the Finance manager sees accounts and balances but cannot create or edit", async () => {
    wrap(<AccountsPage />, "finance");
    const row = (await screen.findByText("Salaam Bank")).closest("tr");
    expect(within(row).getByText("USD 6,800.00")).toBeInTheDocument();
    expect(within(row).getByText("USD 2,000.00")).toBeInTheDocument();                     // received
    expect(screen.getByLabelText("Totals of the filtered list")).toHaveTextContent("Balance USD 19,700.00");
    expect(screen.queryByRole("button", { name: "New account" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("a Super Admin creates an account; the currency is sent in capitals and server errors show on the field", async () => {
    api.post.mockRejectedValueOnce({ response: { status: 400, data: { message: "Validation failed",
      errors: { name: ["Mogadishu already has an account named \"My Bank\"."] } } } });
    wrap(<AccountsPage />, "admin");
    await userEvent.click(await screen.findByRole("button", { name: "New account" }));
    const dlg = within(screen.getByRole("dialog"));
    await userEvent.type(dlg.getByLabelText(/^Name/), "My Bank");
    await userEvent.clear(dlg.getByLabelText(/^Currency/));
    await userEvent.type(dlg.getByLabelText(/^Currency/), "usd");
    await waitFor(() => expect(dlg.getByLabelText(/^Branch/).options.length).toBeGreaterThan(1));
    await userEvent.selectOptions(dlg.getByLabelText(/^Branch/), "b1");
    await userEvent.click(screen.getByRole("button", { name: "Save account" }));
    expect(await dlg.findAllByText("Mogadishu already has an account named \"My Bank\".")).not.toHaveLength(0);
    await userEvent.clear(dlg.getByLabelText(/^Name/));
    await userEvent.type(dlg.getByLabelText(/^Name/), "Dahabshiil");
    await userEvent.click(screen.getByRole("button", { name: "Save account" }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith("/bank-accounts/", expect.objectContaining(
      { name: "Dahabshiil", currency: "USD", branch: "b1", active: true })));
  });

  it("the Accounts screen is not open to Finance employees or other roles", () => {
    expect(canOpen("/finance/accounts", makeHasRole(USERS.clerk))).toBe(false);
    expect(canOpen("/finance/accounts/k1", makeHasRole(USERS.clerk))).toBe(false);
    expect(canOpen("/finance/accounts", makeHasRole({ roles: ["hr"], access: ["hr"] }))).toBe(false);
    expect(canOpen("/finance/accounts", makeHasRole(USERS.finance))).toBe(true);
    expect(canOpen("/finance/accounts", makeHasRole(USERS.admin))).toBe(true);
  });
});

describe("The bank selector in the payment form", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url) => ({ data: url === "/bank-accounts/selector/"
      ? [{ id: "k1", name: "My Bank" }, { id: "k2", name: "Salaam Bank" }] : [] }));
    api.post.mockResolvedValue({ data: { id: "p1", status: "pending" } });
  });

  async function fill(dlg) {
    await userEvent.type(dlg.getByLabelText(/^Transaction reference/), "BT-9");
  }

  it("a Finance employee picks the bank (no balances), it is required, and the payment is sent as Pending", async () => {
    wrap(<RecordPaymentDialog invoice={INVOICE} onClose={() => {}} />, "clerk");
    const dlg = within(screen.getByRole("dialog"));
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/bank-accounts/selector/", { params: { branch: "b1", currency: "USD" } }));
    const select = dlg.getByLabelText(/^Bank account/);
    await waitFor(() => expect([...select.options].map((o) => o.textContent)).toEqual(["— choose the bank —", "My Bank", "Salaam Bank"]));
    expect(dlg.queryByText(/12,500|balance/i, { selector: "option" })).toBeNull();
    expect(dlg.queryByLabelText(/^Status/)).toBeNull();
    expect(dlg.getByRole("note")).toHaveTextContent("Recorded as Pending");
    await fill(dlg);
    await userEvent.click(screen.getByRole("button", { name: "Record payment" }));
    expect(await dlg.findByText("Choose the bank account that received the money.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.selectOptions(select, "k2");
    await userEvent.click(screen.getByRole("button", { name: "Record payment" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/payments/", expect.objectContaining(
      { invoice: "i1", bank_account: "k2", initial_status: "pending", amount: "500.00" })));
  });

  it("the Finance manager also chooses whether it counts now, and overpaying is stopped before sending", async () => {
    wrap(<RecordPaymentDialog invoice={INVOICE} onClose={() => {}} />, "finance");
    const dlg = within(screen.getByRole("dialog"));
    expect(dlg.getByLabelText(/^Status/)).toHaveValue("confirmed");
    expect(dlg.queryByText(/Authorize an overpayment/)).toBeNull();
    await waitFor(() => expect(dlg.getByLabelText(/^Bank account/).options.length).toBe(3));
    await userEvent.selectOptions(dlg.getByLabelText(/^Bank account/), "k1");
    await fill(dlg);
    await userEvent.clear(dlg.getByLabelText(/^Amount/));
    await userEvent.type(dlg.getByLabelText(/^Amount/), "500.01");
    await userEvent.click(screen.getByRole("button", { name: "Record payment" }));
    expect(await dlg.findByText(/Overpayments are not allowed/)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("server errors on the bank appear on the bank field", async () => {
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { bank_account: ["The bank account is in KES but the invoice is in USD. Pick an account in the invoice's currency."] } } } });
    wrap(<RecordPaymentDialog invoice={INVOICE} onClose={() => {}} />, "finance");
    const dlg = within(screen.getByRole("dialog"));
    await waitFor(() => expect(dlg.getByLabelText(/^Bank account/).options.length).toBe(3));
    await userEvent.selectOptions(dlg.getByLabelText(/^Bank account/), "k1");
    await fill(dlg);
    await userEvent.click(screen.getByRole("button", { name: "Record payment" }));
    expect(await dlg.findAllByText(/The bank account is in KES/)).not.toHaveLength(0);
  });

  it("an invoice's payments show the bank used, and a Finance employee can record one", async () => {
    api.get.mockImplementation(async (url) => ({ data: url === "/invoices/i1/" ? INVOICE
      : url === "/invoices/i1/payments/" ? [{ id: "p1", payment_number: "PAY-1", status: "confirmed", amount: "200.00", currency: "USD",
                                             payment_date: "2026-11-02", method: "bank_transfer", reference: "BT-1", bank_account_name: "Salaam Bank" }]
        : [] }));
    wrap(<InvoiceDetailPage />, "clerk", "/finance/invoices/i1");
    expect(await screen.findByTestId("payment-bank")).toHaveTextContent("Salaam Bank");
    expect(screen.getByRole("button", { name: "Record payment" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel invoice" })).toBeNull();
  });
});
