import { createContext, useContext, useEffect } from "react";

export const FALLBACK_LOGO = "/logo.png";          // the official OmniTeckno logo
export const DEFAULT_NAME = "OmniOS";
export const BRANDING_KEY = ["branding"];

export const BrandingContext = createContext(null);

/** { name, logoUrl }. Outside the provider (for example in isolated tests) it falls back to the defaults. */
export const useBranding = () => useContext(BrandingContext) ?? { name: null, logoUrl: null };

/** Sets the browser tab to "<label> · <company>", or just the company. The only place that writes document.title. */
export function useDocumentTitle(label) {
  const brand = useBranding().name || DEFAULT_NAME;
  useEffect(() => { document.title = label ? `${label} · ${brand}` : brand; }, [label, brand]);
}
