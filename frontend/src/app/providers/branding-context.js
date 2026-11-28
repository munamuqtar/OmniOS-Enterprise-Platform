import { createContext, useContext } from "react";

export const FALLBACK_LOGO = "/logo.png";          // the official OmniTeckno logo
export const DEFAULT_NAME = "OmniOS";
export const BRANDING_KEY = ["branding"];

export const BrandingContext = createContext(null);

/** { name, logoUrl }. Outside the provider (for example in isolated tests) it falls back to the defaults. */
export const useBranding = () => useContext(BrandingContext) ?? { name: null, logoUrl: null };
