import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useAuth } from "../../app/providers/auth-context";
import { useApiAction } from "../../hooks/useApiAction";
import { useDetail } from "../../hooks/useDetail";
import { useFormState } from "../../hooks/useFormState";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, formatMoney } from "../../utils/format";
import { hhmm, workingDaysLabel } from "../../utils/hr";
import FormDialog from "../../components/modals/FormDialog";
import EmptyState from "../../components/common/EmptyState";
import { TextField } from "../../components/forms/fields";
import { BalanceTiles } from "../me/MyProfilePage";
import PageHeader from "../../components/common/PageHeader";
import InfoGrid from "../../components/common/InfoGrid";
import StatusBadge from "../../components/common/StatusBadge";
import ErrorBanner from "../../components/common/ErrorBanner";
import { Spinner } from "../../components/common/Spinner";
import { EMPLOYEE_PASSWORD_HINT, employeePasswordError } from "../../utils/passwords";
import EmployeeFormModal from "./EmployeeFormModal";

function ResetPassword({ employee, onClose }) {
  const form = useFormState({ password: "" });
  const [done, setDone] = useState(false);
  const reset = useApiAction(async (body) => unwrap(await api.post(`/employees/${employee.id}/reset-password/`, body)));
  async function submit(e) {
    e.preventDefault();
    const tooShort = employeePasswordError(form.values.password);
    if (tooShort) { form.setErrors({ password: tooShort }); return; }
    const r = await reset.run(form.values);
    if (r.ok) setDone(true); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title={`Reset password: ${employee.user_name}`} formId="reset-form" busy={reset.busy}
                error={reset.error && firstError(reset.error)} onClose={onClose} submitLabel="Reset password" disabled={done}>
      {done ? <div className="banner success">Password changed. Give it to the employee now; it is not shown again.</div> : (
        <form id="reset-form" onSubmit={submit}>
          <TextField form={form} name="password" label="New password" type="password" required autoComplete="new-password"
                     hint={`${EMPLOYEE_PASSWORD_HINT}. A login with another role needs a strong password.`} />
        </form>
      )}
    </FormDialog>
  );
}

function EmployeeTimeOff({ id }) {
  const q = useQuery({ queryKey: ["/time-off/", "employee", id],
                       queryFn: async () => unwrap(await api.get("/time-off/", { params: { employee: id, status: "approved" } })).results });
  const bal = useQuery({ queryKey: ["/time-off/", "balance", id],
                         queryFn: async () => unwrap(await api.get("/time-off/balance/", { params: { employee: id } })) });
  return (
    <section className="card panel-gap">
      <h3>Leave</h3>
      {bal.data && <BalanceTiles balance={bal.data} />}
      {q.data?.length ? (
        <ul className="activity">
          {q.data.map((t) => <li key={t.id}><strong>{t.type_label}</strong> {formatDate(t.start_date)} – {formatDate(t.end_date)} ({t.days} day(s))</li>)}
        </ul>
      ) : <EmptyState title="No approved time off" />}
    </section>
  );
}

export default function EmployeeDetailPage() {
  const { id } = useParams();
  const { hasRole } = useAuth();
  const employee = useDetail("/employees/", id);
  const [editing, setEditing] = useState(false);
  const [resetting, setResetting] = useState(false);
  const qc = useQueryClient();
  const account = useApiAction(async (is_active) => unwrap(await api.post(`/employees/${id}/account/`, { is_active })),
                               { onSuccess: () => qc.invalidateQueries({ queryKey: ["/employees/"] }) });

  if (employee.isLoading) return <Spinner />;
  if (employee.error) return <ErrorBanner message={parseApiError(employee.error).message} onRetry={employee.refetch} />;
  const e = employee.data;

  return (
    <>
      <PageHeader title={<>{e.full_name} <StatusBadge status={e.status} /></>}
                  subtitle={`${e.employee_number}${e.position ? ` · ${e.position}` : ""}`}
                  actions={
                    <>
                      <Link className="btn btn-ghost" to="/hr/employees">Back</Link>
                      {hasRole("hr") && e.user && <button className="btn btn-ghost" onClick={() => setResetting(true)}>Reset password</button>}
                      {hasRole("hr") && e.user && (
                        <button className={`btn ${e.account_active ? "btn-danger" : "btn-ghost"}`} disabled={account.busy}
                                onClick={() => account.run(!e.account_active)}>{e.account_active ? "Deactivate login" : "Activate login"}</button>
                      )}
                      {hasRole("hr") && <button className="btn btn-primary" onClick={() => setEditing(true)}>Edit</button>}
                    </>
                  } />
      {account.error && <div className="banner error" role="alert">{firstError(account.error)}</div>}
      <div className="section-grid">
        <section className="card">
          <h3>Details</h3>
          <InfoGrid items={[["Email", e.email], ["Phone", e.phone || null], ["Address", e.address || null],
            ["Department", e.work_department_label], ["Position", e.position || null], ["Branch", e.branch_name],
            ["Hire date", formatDate(e.hire_date)],
            ["Login account", e.user_name ? `${e.user_name}${e.account_active ? "" : " (deactivated)"}` : null]]} />
        </section>
        <section className="card">
          <h3>Working hours and pay</h3>
          <InfoGrid items={[["Working days", workingDaysLabel(e.working_days)], ["Hours", `${hhmm(e.work_start)} – ${hhmm(e.work_end)}`],
            ["Hours per day", e.hours_per_day],
            ["Monthly salary", e.salary !== undefined ? formatMoney(e.salary, e.salary_currency) : "Not visible to your role"]]} />
        </section>
      </div>
      {hasRole("hr") && <EmployeeTimeOff id={id} />}
      {resetting && <ResetPassword employee={e} onClose={() => setResetting(false)} />}
      {editing && <EmployeeFormModal employee={e} onClose={() => setEditing(false)} onSaved={() => setEditing(false)} />}
    </>
  );
}