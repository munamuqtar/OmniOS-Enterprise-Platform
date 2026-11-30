import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../services/api/client";
import BrandingProvider from "../../app/providers/BrandingProvider";
import { useDocumentTitle } from "../../app/providers/branding-context";

function Title() { useDocumentTitle(); return null; }   // what AppLayout and LoginPage do
import Logo from "./Logo";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn() }, unwrap: (res) => res.data }));

const setup = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BrandingProvider><Title /><Logo height={40} /></BrandingProvider>
  </QueryClientProvider>
);

describe("Logo and branding", () => {
  beforeEach(() => { vi.clearAllMocks(); document.title = "OmniOS"; });

  it("shows the uploaded company logo, its name as alt text, and sets the tab title", async () => {
    api.get.mockResolvedValue({ data: { name: "Horizon Group", logo_url: "/media/logos/horizon.png" } });
    setup();
    const img = await screen.findByAltText("Horizon Group logo");
    expect(img).toHaveAttribute("src", "/media/logos/horizon.png");
    expect(img.style.objectFit).toBe("contain");
    expect(img.style.maxHeight).toBe("40px");
    await waitFor(() => expect(document.title).toBe("Horizon Group"));
    expect(api.get).toHaveBeenCalledWith("/branding/");
  });

  it("falls back to the OmniTeckno logo when the company logo fails to load", async () => {
    api.get.mockResolvedValue({ data: { name: "Horizon Group", logo_url: "/media/logos/missing.png" } });
    setup();
    const img = await screen.findByAltText("Horizon Group logo");
    fireEvent.error(img);
    expect(img).toHaveAttribute("src", "/logo.png");
    fireEvent.error(img);                                   // no loop if the fallback itself fails
    expect(img).toHaveAttribute("src", "/logo.png");
  });

  it("uses the OmniTeckno logo when no logo is uploaded", async () => {
    api.get.mockResolvedValue({ data: { name: "Horizon Group", logo_url: null } });
    setup();
    await waitFor(() => expect(document.title).toBe("Horizon Group"));
    expect(screen.getByAltText("Horizon Group logo")).toHaveAttribute("src", "/logo.png");
  });

  it("keeps the defaults when branding cannot be loaded", async () => {
    api.get.mockRejectedValue({ response: { status: 500, data: {} } });
    setup();
    expect(screen.getByAltText("OmniOS logo")).toHaveAttribute("src", "/logo.png");
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    expect(document.title).toBe("OmniOS");
  });
});
