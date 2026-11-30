import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../../services/api/client";
import * as authApi from "../../services/api/auth";
import BrandingProvider from "./BrandingProvider";
import AuthProvider from "./AuthProvider";
import { useAuth } from "./auth-context";
import { BRANDING_KEY, useBranding, useDocumentTitle } from "./branding-context";
import Logo from "../../components/common/Logo";
import OrganizationPage from "../../pages/settings/OrganizationPage";

vi.mock("../../services/api/client", () => ({
  api: { get: vi.fn(), put: vi.fn(), post: vi.fn() }, unwrap: (res) => res.data,
  setAuthLostHandler: vi.fn(), tokens: { access: null, refresh: null, clear: vi.fn(), save: vi.fn() },
}));
vi.mock("../../services/api/auth", () => ({ login: vi.fn(), fetchMe: vi.fn(), logout: vi.fn() }));

let org;
const brandingBody = () => ({ name: org.name, logo_url: org.logo ? "/media/logos/new.png" : null });

/** The parts of the real shell that show the branding: sidebar name and logo, tab title, and the Organization page. */
function Shell() {
  const { user, login, logout } = useAuth();
  const brand = useBranding();
  useDocumentTitle(user ? "Organization" : undefined);
  return (
    <>
      <aside data-testid="sidebar"><Logo height={40} /><span>{brand.name}</span></aside>
      {user
        ? <><button onClick={() => logout()}>sign out</button><OrganizationPage /></>
        : <button onClick={() => login("admin", "x")}>sign in</button>}
    </>
  );
}

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <BrandingProvider><AuthProvider><MemoryRouter><Shell /></MemoryRouter></AuthProvider></BrandingProvider>
    </QueryClientProvider>
  );
  return client;
}

describe("Branding survives sign-in and sign-out (regression: queryClient.clear() orphaned the branding query)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    org = { id: "o1", name: "Horizon Group Ltd", company_code: "HZN", email: "", phone: "", address: "", status: "active", logo: null };
    api.get.mockImplementation(async (url) => ({ data: url === "/branding/" ? brandingBody() : { results: [org] } }));
    api.put.mockImplementation(async () => { org = { ...org, name: "hilaal company", logo: "/media/logos/new.png" }; return { data: org }; });
    authApi.login.mockResolvedValue({ username: "admin", roles: ["super_admin"], branches: [] });
    authApi.logout.mockResolvedValue();
  });

  it("updates the sidebar, logo and tab title after saving, and the login page after sign-out", async () => {
    setup();
    const sidebar = screen.getByTestId("sidebar");
    await waitFor(() => expect(sidebar).toHaveTextContent("Horizon Group Ltd"));
    await userEvent.click(screen.getByText("sign in"));                 // resets the cache, as the real login does

    const name = await screen.findByLabelText(/Company name/);
    await userEvent.clear(name);
    await userEvent.type(name, "hilaal company");
    await userEvent.upload(document.querySelector('input[type="file"]'), new File(["png"], "new.png", { type: "image/png" }));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(sidebar).toHaveTextContent("hilaal company"));
    expect(sidebar.querySelector("img")).toHaveAttribute("src", "/media/logos/new.png");
    expect(document.title).toBe("Organization · hilaal company");
    expect(document.querySelector("img.logo-preview")).toHaveAttribute("src", "/media/logos/new.png");

    await userEvent.click(screen.getByText("sign out"));
    await screen.findByText("sign in");
    expect(sidebar).toHaveTextContent("hilaal company");
    expect(sidebar.querySelector("img")).toHaveAttribute("src", "/media/logos/new.png");
    await waitFor(() => expect(document.title).toBe("hilaal company"));
  });

  it("keeps the public branding query but drops the user's data on sign-in and sign-out", async () => {
    const client = setup();
    await waitFor(() => expect(client.getQueryData(BRANDING_KEY)).toBeTruthy());
    client.setQueryData(["/employees/", {}], { results: ["private"] });
    await userEvent.click(screen.getByText("sign in"));
    await screen.findByText("sign out");
    expect(client.getQueryData(["/employees/", {}])).toBeUndefined();
    expect(client.getQueryCache().find({ queryKey: BRANDING_KEY })).toBeDefined();

    client.setQueryData(["/employees/", {}], { results: ["private"] });
    await userEvent.click(screen.getByText("sign out"));
    await screen.findByText("sign in");
    expect(client.getQueryData(["/employees/", {}])).toBeUndefined();
    expect(client.getQueryCache().find({ queryKey: BRANDING_KEY })).toBeDefined();
  });
});
