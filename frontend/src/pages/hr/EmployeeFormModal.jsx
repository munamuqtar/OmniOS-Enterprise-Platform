import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useBranchOptions } from "../../hooks/useBranchOptions";
import { useDepartments } from "../../hooks/useDepartments";
import { useFormState } from "../../hooks/useFormState";
import { firstError } from "../../utils/errors";
import { todayIso } from "../../utils/format";
import { WEEKDAYS, hhmm } from "../../utils/hr";
import FormDialog from "../../components/modals/FormDialog";
import Modal from "../../components/modals/Modal";
import { CheckboxGroup, LookupField, SelectField, TextAreaField, TextField } from "../../components/forms/fields";
import { EMPLOYEE_STATUSES } from "../../utils/constants";
import { DEPARTMENTS } from "../../utils/roles";

const DAY_OPTIONS = WEEKDAYS.map((label, value) => ({ value, label }));

/** Shown once after the employee is created: the password is not stored anywhere it can be read again. */
function Credentials({ employee, username, password, onDone }) {
  return (
    <Modal title="Employee and login created" onClose={onDone}
           footer={<button className="btn btn-primary" onClick={onDone}>I have noted the password</button>}>
      <p>Give these sign-in details to <strong>{employee.full_name}</strong>. The password is shown only now; HR can reset it later.</p>
      <div className="credentials" aria-label="Login details">Username: {username}<br />Password: {password}</div>
    </Modal>
  );
}

export default function EmployeeFormModal({ employee, onClose, onSaved }) {
  const qc = useQueryClient();
  const branches = useBranchOptions();
  const departments = useDepartments();
  const [created, setCreated] = useState(null);
  const form = useFormState({
    employee_number: employee?.employee_number ?? "",
    full_name: employee ? `${employee.first_name} ${employee.last_name}`.trim() : "",
    email: employee?.email ?? "", phone: employee?.phone ?? "", address: employee?.address ?? "",
    department: employee?.department ?? "", work_department: employee?.work_department ?? "", position: employee?.position ?? "",
    branch: employee?.branch ?? (branches.length === 1 ? branches[0].id : ""),
    hire_date: employee?.hire_date ?? todayIso(), status: employee?.status ?? "active", user: employee?.user ?? "",
    salary: employee?.salary ?? "", salary_currency: employee?.salary_currency ?? "USD",
    work_start: hhmm(employee?.work_start ?? "08:00"), work_end: hhmm(employee?.work_end ?? "16:00"),
    hours_per_day: employee?.hours_per_day ?? "8", working_days: employee?.working_days ?? [0, 1, 2, 3, 4],
    username: "", password: "",
  });
  const save = useApiAction(
    async (body) => unwrap(employee ? await api.put(`/employees/${employee.id}/`, body) : await api.post("/employees/", body)),
    { onSuccess: () => qc.invalidateQueries({ queryKey: ["/employees/"] }) }
  );
  async function submit(e) {
    e.preventDefault();
    const v = form.values;
    const errors = {};
    if (!v.full_name.trim().includes(" ")) errors.full_name = "Enter the first and last name.";
    if (!v.working_days.length) errors.working_days = "Pick at least one working day.";
    if (!v.work_department) errors.work_department = "Pick the employee's department.";
    if (v.work_end <= v.work_start) errors.work_end = "The working day must end after it starts.";
    if (!employee && !v.username.trim()) errors.username = "Enter a username for the login.";
    if (!employee && v.password.length < 8) errors.password = "Use at least 8 characters.";
    if (Object.keys(errors).length) { form.setErrors(errors); return; }
    const { username, password, ...rest } = v;
    const body = { ...rest, employee_number: v.employee_number || undefined, department: v.department || null,
                   salary: v.salary === "" ? undefined : v.salary, user: v.user || null,
                   ...(employee ? {} : { username: username.trim(), password }) };
    if (!employee) delete body.user;
    const r = await save.run(body);
    if (!r.ok) { form.setErrors(r.error.fields); return; }
    if (employee) onSaved(r.data); else setCreated({ employee: r.data, username: username.trim(), password });
  }
  if (created) return <Credentials {...created} onDone={() => onSaved(created.employee)} />;
  return (
    <FormDialog title={employee ? "Edit employee" : "New employee"} formId="employee-form" busy={save.busy}
                error={save.error && firstError(save.error)} onClose={onClose} submitLabel={employee ? "Save employee" : "Create employee and login"}>
      <form id="employee-form" onSubmit={submit} noValidate>
        <TextField form={form} name="full_name" label="Full name" required />
        <div className="form-row">
          <TextField form={form} name="email" label="Email" type="email" required />
          <TextField form={form} name="phone" label="Phone" type="tel" />
        </div>
        <div className="form-row">
          <SelectField form={form} name="work_department" label="Department" required options={DEPARTMENTS}
                       hint="Sales: CRM and Sales. Project: tasks. Finance: finance screens (read only)." />
          <TextField form={form} name="position" label="Position" />
        </div>
        <SelectField form={form} name="department" label="Org. unit" options={departments.map((d) => ({ value: d.id, label: d.name }))} />
        <div className="form-row">
          <SelectField form={form} name="branch" label="Branch" required options={branches.map((b) => ({ value: b.id, label: b.name }))} />
          <TextField form={form} name="hire_date" label="Hire date" type="date" required />
        </div>
        <fieldset className="fieldset">
          <legend>Working hours</legend>
          <div className="form-row">
            <TextField form={form} name="work_start" label="Starts" type="time" required />
            <TextField form={form} name="work_end" label="Ends" type="time" required />
          </div>
          <TextField form={form} name="hours_per_day" label="Hours per day" type="number" min="0.5" max="24" step="0.5" required />
          <CheckboxGroup form={form} name="working_days" label="Working days" options={DAY_OPTIONS} />
        </fieldset>
        <div className="form-row">
          <TextField form={form} name="salary" label="Monthly salary" type="number" min="0" step="0.01" />
          <TextField form={form} name="salary_currency" label="Currency" maxLength={3} />
        </div>
        {!employee && (
          <fieldset className="fieldset">
            <legend>Login</legend>
            <div className="form-row">
              <TextField form={form} name="username" label="Username" required autoComplete="off" />
              <TextField form={form} name="password" label="Initial password" type="password" required autoComplete="new-password"
                         hint="At least 8 characters, not too common, not like the name." />
            </div>
            <small className="muted">The login gets the Employee role and this branch.</small>
          </fieldset>
        )}
        {employee && <SelectField form={form} name="status" label="Employment status" options={EMPLOYEE_STATUSES} required />}
        {employee && !employee.user && (
          <LookupField form={form} name="user" label="Link an existing login" endpoint="/lookups/users/" params={{ unlinked: 1 }}
                       labelOf={(u) => `${u.name} (${u.username})`} />
        )}
        <TextField form={form} name="employee_number" label="Employee number" hint="Leave empty to generate one." />
        <TextAreaField form={form} name="address" label="Address" rows={2} />
      </form>
    </FormDialog>
  );
}
