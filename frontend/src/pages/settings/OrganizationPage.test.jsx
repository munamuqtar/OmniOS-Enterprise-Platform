import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../../services/api/client";
import BrandingProvider from "../../app/providers/BrandingProvider";
import { useDocumentTitle } from "../../app/providers/branding-context";

function Title() { useDocumentTitle(); return null; }   // what AppLayout and LoginPage do
import Logo from "../../components/common/Logo";
import OrganizationPage from "./OrganizationPage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, unwrap: (res) => res.data }));

let org;
const branding = () => ({ name: org.name, logo_url: org.logo ? "/media/logos/new.png" : null });

function setup() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <BrandingProvider>
        <MemoryRouter>
          <Title />
          <header data-testid="sidebar"><Logo height={40} /></header>
          <OrganizationPage />
        </MemoryRouter>
      </BrandingProvider>
    </QueryClientProvider>
  );
}

describe("Organization settings drive the branding", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    org = { id: "o1", name: "Horizon Group", company_code: "HZN", email: "", phone: "", address: "", status: "active", logo: null };
    api.get.mockImplementation(async (url) => ({ data: url === "/branding/" ? branding() : { results: [org] } }));
  });

  it("updates the sidebar logo and the tab title right after saving, without a reload", async () => {
    api.put.mockImplementation(async () => {
      org = { ...org, name: "Horizon Holdings", logo: "https://x/media/logos/new.png" };
      return { data: org };
    });
    setup();
    expect(await screen.findByAltText("Horizon Group logo")).toHaveAttribute("src", "/logo.png");
    const name = screen.getByLabelText(/Company name/);
    await userEvent.clear(name);
    await userEvent.type(name, "Horizon Holdings");
    const file = new File(["png"], "new.png", { type: "image/png" });
    await userEvent.upload(document.querySelector('input[type="file"]'), file);
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(document.title).toBe("Horizon Holdings"));
    const sidebar = screen.getByTestId("sidebar");
    await waitFor(() => expect(sidebar.querySelector("img")).toHaveAttribute("src", "/media/logos/new.png"));
    expect(sidebar.querySelector("img")).toHaveAttribute("alt", "Horizon Holdings logo");
    expect(api.get.mock.calls.filter(([u]) => u === "/branding/").length).toBe(2);   // loaded once, refetched once
  });

  it("shows the server's field error for a rejected logo", async () => {
    api.put.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { logo: ["The logo must be a PNG, JPG or WebP image."] } } } });
    setup();
    await screen.findByAltText("Horizon Group logo");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findAllByText("The logo must be a PNG, JPG or WebP image.")).not.toHaveLength(0);
  });
});
