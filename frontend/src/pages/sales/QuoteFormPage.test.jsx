import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import QuoteFormPage from "./QuoteFormPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

const kaah = { id: "c1", name: "Kaah Express", email: "ops@kaah.test", branch: "b1" };
const sahan = { id: "c2", name: "Sahan Foods", email: "info@sahan.test", branch: "b1" };

function setup() {
  const user = { username: "s", roles: ["sales"], branches: [{ id: "b1", name: "Mogadishu" }] };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter initialEntries={["/sales/quotations/new"]}>
          <Routes>
            <Route path="/sales/quotations/new" element={<QuoteFormPage />} />
            <Route path="/sales/quotations/:id" element={<p>Quotation page</p>} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

async function fillLine() {
  await userEvent.type(screen.getByLabelText("Description 1"), "Delivery app");
  await userEvent.type(screen.getByLabelText("Unit price 1"), "1200");
}
const lastBody = () => api.post.mock.calls.at(-1)[1];

describe("Quotation customer combobox", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url, cfg) => {
      if (url === "/clients/") {
        const s = (cfg?.params?.search ?? "").toLowerCase();
        return { data: { results: [kaah, sahan].filter((c) => c.name.toLowerCase().includes(s)) } };
      }
      return { data: { results: [] } };
    });
    api.post.mockResolvedValue({ data: { id: "q1" } });
  });

  it("searches the branch's customers and uses the chosen one", async () => {
    setup();
    const box = screen.getByRole("combobox", { name: /Customer/ });
    await userEvent.type(box, "sah");
    await userEvent.click(await screen.findByRole("option", { name: /Sahan Foods/ }));
    expect(box).toHaveValue("Sahan Foods");
    expect(screen.getByLabelText(/^Customer name/)).toHaveValue("Sahan Foods");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/clients/", { params: { search: "sah", branch: "b1", status: "active" } }));
    await fillLine();
    await userEvent.click(screen.getByRole("button", { name: "Save quotation" }));
    await screen.findByText("Quotation page");
    expect(lastBody()).toMatchObject({ client: "c2", customer_name: "Sahan Foods", customer_email: "info@sahan.test" });
    expect(lastBody()).not.toHaveProperty("new_customer");
  });

  it("can be used with the keyboard", async () => {
    setup();
    const box = screen.getByRole("combobox", { name: /Customer/ });
    await userEvent.type(box, "kaah");
    await screen.findByRole("option", { name: /Kaah Express/ });
    expect(box).toHaveAttribute("aria-expanded", "true");
    await userEvent.keyboard("{Enter}");
    expect(box).toHaveValue("Kaah Express");
  });

  it("creates a new customer inline, validating email and phone first", async () => {
    setup();
    await userEvent.type(screen.getByRole("combobox", { name: /Customer/ }), "Hiigsi Travel");
    await userEvent.click(await screen.findByRole("option", { name: 'Create new customer "Hiigsi Travel"' }));
    const group = screen.getByRole("group", { name: "New customer" });
    expect(screen.getByLabelText(/Customer name/)).toHaveValue("Hiigsi Travel");
    await userEvent.type(screen.getByLabelText(/^Email/), "bad");
    await userEvent.type(screen.getByLabelText(/^Phone/), "abc");
    await fillLine();
    await userEvent.click(screen.getByRole("button", { name: "Save quotation" }));
    expect(await screen.findByText(/valid email address/)).toBeInTheDocument();
    expect(screen.getByText(/valid phone number/)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.clear(screen.getByLabelText(/^Email/));
    await userEvent.type(screen.getByLabelText(/^Email/), "go@hiigsi.test");
    await userEvent.clear(screen.getByLabelText(/^Phone/));
    await userEvent.type(screen.getByLabelText(/^Phone/), "+252 61 777 8899");
    await userEvent.click(screen.getByRole("button", { name: "Save quotation" }));
    await screen.findByText("Quotation page");
    expect(lastBody().new_customer).toEqual({ name: "Hiigsi Travel", email: "go@hiigsi.test", phone: "+252 61 777 8899" });
    expect(lastBody()).not.toHaveProperty("client");
    expect(group).toBeTruthy();
  });

  it("offers the existing customer when the server finds a duplicate", async () => {
    api.post.mockRejectedValueOnce({ response: { status: 400, data: { message: "Validation failed", errors: {
      new_customer: { email: ["A customer with this email already exists: Kaah Express (ops@kaah.test). Use the existing customer instead."] },
      existing_customer: { id: "c1", name: "Kaah Express", email: "ops@kaah.test" } } } } });
    setup();
    await userEvent.type(screen.getByRole("combobox", { name: /Customer/ }), "Kaah Ltd");
    await userEvent.click(await screen.findByRole("option", { name: /Create new customer/ }));
    await userEvent.type(screen.getByLabelText(/^Email/), "ops@kaah.test");
    await userEvent.type(screen.getByLabelText(/^Phone/), "+252 61 222 3344");
    await fillLine();
    await userEvent.click(screen.getByRole("button", { name: "Save quotation" }));
    expect((await screen.findAllByText(/already exists: Kaah Express/)).length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Use Kaah Express" }));
    expect(screen.getByRole("combobox", { name: /Customer/ })).toHaveValue("Kaah Express");
    await userEvent.click(screen.getByRole("button", { name: "Save quotation" }));
    await screen.findByText("Quotation page");
    expect(lastBody()).toMatchObject({ client: "c1" });
    expect(lastBody()).not.toHaveProperty("new_customer");
  });

  it("asks for a customer before saving", async () => {
    setup();
    await fillLine();
    await userEvent.click(screen.getByRole("button", { name: "Save quotation" }));
    expect(await screen.findByText(/Select a customer, or choose Create new customer/)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });
});
