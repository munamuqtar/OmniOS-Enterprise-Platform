import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { BRANDING_KEY, BrandingContext, DEFAULT_NAME } from "./branding-context";

/** Loads the public company name and logo once; saving the Organization form invalidates BRANDING_KEY. */
export default function BrandingProvider({ children }) {
  const q = useQuery({
    queryKey: BRANDING_KEY,
    queryFn: async () => unwrap(await api.get("/branding/")),
    staleTime: 60 * 60 * 1000,
  });
  const name = q.data?.name || null;
  const logoUrl = q.data?.logo_url || null;

  useEffect(() => { document.title = name || DEFAULT_NAME; }, [name]);

  return <BrandingContext.Provider value={{ name, logoUrl }}>{children}</BrandingContext.Provider>;
}
