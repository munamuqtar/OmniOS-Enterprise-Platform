/** Employee logins set by HR or a Super Admin: at least 3 characters (demo convenience; see the backend's
 *  apps/accounts/passwords.py). Every other role keeps the server's strong policy. */
export const EMPLOYEE_PASSWORD_MIN = 3;
export const EMPLOYEE_PASSWORD_HINT = "Minimum 3 characters";

export const employeePasswordError = (password) =>
  ((password ?? "").length < EMPLOYEE_PASSWORD_MIN ? `Use at least ${EMPLOYEE_PASSWORD_MIN} characters.` : null);
