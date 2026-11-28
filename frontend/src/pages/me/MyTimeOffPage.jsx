import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";
import { useApiAction } from "../../hooks/useApiAction";
import { useFormState } from "../../hooks/useFormState";
import { usePaginatedList } from "../../hooks/usePaginatedList";
import { firstError, parseApiError } from "../../utils/errors";
import { formatDate, todayIso } from "../../utils/format";
import { TIME_OFF_TYPES, countWorkingDays } from "../../utils/hr";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import DataTable from "../../components/tables/DataTable";
import FormDialog from "../../components/modals/FormDialog";
import { SelectField, TextAreaField, TextField } from "../../components/forms/fields";
import { BalanceTiles } from "./MyProfilePage";

function RequestDialog({ workingDays, onClose }) {
  const qc = useQueryClient();
  const form = useFormState({ type: "annual", start_date: todayIso(7), end_date: todayIso(7), reason: "" });
  const save = useApiAction(async (body) => unwrap(await api.post("/time-off/", body)),
                            { onSuccess: () => qc.invalidateQueries({ queryKey: ["/time-off/"] }) });
  const v = form.values;
  const days = countWorkingDays(v.start_date, v.end_date, workingDays);
  async function submit(e) {
    e.preventDefault();
    if (v.end_date < v.start_date) { form.setErrors({ end_date: "The end date cannot be before the start date." }); return; }
    const r = await save.run(v);
    if (r.ok) onClose(); else form.setErrors(r.error.fields);
  }
  return (
    <FormDialog title="Request time off" formId="timeoff-form" busy={save.busy} error={save.error && firstError(save.error)}
                onClose={onClose} submitLabel="Send request">
      <form id="timeoff-form" onSubmit={submit}>
        <SelectField form={form} name="type" label="Type" required options={TIME_OFF_TYPES} />
        <div className="form-row">
          <TextField form={form} name="start_date" label="Start date" type="date" required />
          <TextField form={form} name="end_date" label="End date" type="date" min={v.start_date} required />
        </div>
        <p className="muted">{days} working day(s){v.type === "unpaid" ? ", deducted from that month's pay" : ""}.</p>
        <TextAreaField form={form} name="reason" label="Reason" required />
      </form>
    </FormDialog>
  );
}

export default function MyTimeOffPage() {
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const list = usePaginatedList("/time-off/");
  const balance = useQuery({ queryKey: ["/time-off/", "balance"], queryFn: async () => unwrap(await api.get("/time-off/balance/")) });
  const me = useQuery({ queryKey: ["/employees/", "me"], queryFn: async () => unwrap(await api.get("/employees/me/")) });
  const cancel = useApiAction(async (id) => unwrap(await api.post(`/time-off/${id}/cancel/`)),
                              { onSuccess: () => qc.invalidateQueries({ queryKey: ["/time-off/"] }) });
  const columns = [
    { key: "type_label", header: "Type" },
    { key: "dates", header: "Dates", render: (r) => `${formatDate(r.start_date)} – ${formatDate(r.end_date)}` },
    { key: "days", header: "Days" },
    { key: "reason", header: "Reason" },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
    { key: "decision", header: "Decision", render: (r) => r.decision_reason || (r.decided_by_name ? `by ${r.decided_by_name}` : "—") },
    { key: "actions", header: "", render: (r) => r.status === "pending" && (
      <button className="btn btn-ghost" disabled={cancel.busy} onClick={() => cancel.run(r.id)}>Cancel</button>
    ) },
  ];
  return (
    <>
      <PageHeader title="My time off" subtitle="Requests go to HR or your branch manager."
                  actions={<button className="btn btn-primary" onClick={() => setAsking(true)}>Request time off</button>} />
      {balance.data && <BalanceTiles balance={balance.data} />}
      {cancel.error && <div className="banner error" role="alert">{firstError(cancel.error)}</div>}
      <DataTable columns={columns} rows={list.rows} loading={list.isLoading}
                 error={list.error && parseApiError(list.error).message} onRetry={list.refetch}
                 emptyTitle="No requests yet" emptyHint="Request annual, sick, unpaid or other leave."
                 pagination={{ page: list.page, pageSize: list.pageSize, count: list.count, onPage: list.setPage }} />
      {asking && <RequestDialog workingDays={me.data?.employee.working_days} onClose={() => setAsking(false)} />}
    </>
  );
}
