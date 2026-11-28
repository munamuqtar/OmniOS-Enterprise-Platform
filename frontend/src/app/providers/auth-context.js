import { createContext, useContext } from "react";

export const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

/**
 * Super Admin passes every check. hasRole() with no roles means "Super Admin only".
 * Checks use the server's `access` list: the roles plus the work areas they open ("sales" = a Sales Manager or
 * an Employee of the Sales department, "project_team" and "finance_team" for those departments).
 */
export const makeHasRole = (user) => (...roles) => {
  if (!user) return false;
  const have = user.access ?? user.roles;
  return user.roles.includes("super_admin") || roles.some((r) => have.includes(r));
};