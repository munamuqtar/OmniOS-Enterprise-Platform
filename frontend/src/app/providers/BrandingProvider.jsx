import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { BRANDING_KEY, BrandingContext } from "./branding-context";

/**
 * Loads the public company name and logo. Saving the Organization form invalidates BRANDING_KEY; sign-in and
 * sign-out keep this query in the cache (see clearUserData), so that invalidation always reaches it.
 * Other open tabs pick a change up when they regain focus.
 */
export default function BrandingProvider({ children }) {
  const q = useQuery({
    queryKey: BRANDING_KEY,
    queryFn: async () => unwrap(await api.get("/branding/")),
    staleTime: 60 * 1000,
    refetchOnWindowFocus: true,
  });
  const name = q.data?.name || null;
  const logoUrl = q.data?.logo_url || null;

  return <BrandingContext.Provider value={{ name, logoUrl }}>{children}</BrandingContext.Provider>;
}
