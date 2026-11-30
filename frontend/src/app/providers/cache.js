import { BRANDING_KEY } from "./branding-context";

const PUBLIC_KEYS = [BRANDING_KEY[0]];

/**
 * Drops everything cached for the signed-in user, but keeps public queries such as the branding.
 * queryClient.clear() must not be used for this: it also removes queries that mounted components still observe
 * (BrandingProvider never unmounts), which then keep showing their old data and are never found by
 * invalidateQueries again.
 */
export function clearUserData(queryClient) {
  queryClient.cancelQueries({ predicate: (q) => !PUBLIC_KEYS.includes(q.queryKey[0]) });
  queryClient.removeQueries({ predicate: (q) => !PUBLIC_KEYS.includes(q.queryKey[0]) });
  queryClient.getMutationCache().clear();
}
