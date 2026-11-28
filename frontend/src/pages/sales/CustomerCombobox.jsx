import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../../services/api/client";

/**
 * Customer picker for quotations: type to search the customers of the branch, or choose
 * "Create new customer" and type the name, email and phone right here.
 *
 * value: { mode: "existing", id, name, email } | { mode: "new", name, email, phone } | null
 * errors: { client?, name?, email?, phone? } field messages; existing: a customer the server suggests instead.
 */
export default function CustomerCombobox({ value, onChange, branch, allowNew = true, errors = {}, existing }) {
  const id = useId();
  const [text, setText] = useState(value?.mode === "existing" ? value.name ?? "" : "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const q = useQuery({
    queryKey: ["/clients/", "combobox", text.trim(), branch], enabled: open, staleTime: 30000,
    queryFn: async () => unwrap(await api.get("/clients/", { params: { search: text.trim() || undefined, branch: branch || undefined,
                                                                         status: "active" } })).results,
  });
  const matches = (q.data ?? []).slice(0, 8);
  const options = [...matches.map((c) => ({ kind: "existing", c })), ...(allowNew ? [{ kind: "new" }] : [])];

  const pick = (opt) => {
    setOpen(false);
    if (!opt) return;
    if (opt.kind === "existing") {
      setText(opt.c.name);
      onChange({ mode: "existing", id: opt.c.id, name: opt.c.name, email: opt.c.email, branch: opt.c.branch });
    } else {
      onChange({ mode: "new", name: text.trim(), email: "", phone: "" });
    }
  };
  function onKeyDown(e) {
    if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, options.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter" && open) { e.preventDefault(); pick(options[active]); }
    else if (e.key === "Escape") setOpen(false);
  }
  const optionId = (i) => `${id}-opt-${i}`;

  if (value?.mode === "new") {
    const set = (k) => (e) => onChange({ ...value, [k]: e.target.value });
    const field = (k, label, type = "text") => (
      <label className={`field ${errors[k] ? "has-error" : ""}`}>
        <span>{label}<b aria-hidden="true"> *</b></span>
        <input className="input" type={type} value={value[k]} onChange={set(k)} required aria-invalid={!!errors[k]} />
        {errors[k] && <small className="error-text" role="alert">{errors[k]}</small>}
      </label>
    );
    return (
      <fieldset className="fieldset" aria-label="New customer">
        <legend>New customer</legend>
        {field("name", "Customer name")}
        <div className="form-row">{field("email", "Email", "email")}{field("phone", "Phone", "tel")}</div>
        {existing && (
          <div className="banner info">
            <span>{existing.name} ({existing.email}) already exists in this branch.</span>
            <button type="button" className="btn btn-ghost"
                    onClick={() => { setText(existing.name); onChange({ mode: "existing", id: existing.id, name: existing.name, email: existing.email }); }}>
              Use {existing.name}
            </button>
          </div>
        )}
        <button type="button" className="link" onClick={() => { onChange(null); setOpen(true); }}>Search existing customers instead</button>
      </fieldset>
    );
  }

  return (
    <div className={`field combobox ${errors.client ? "has-error" : ""}`}>
      <label htmlFor={`${id}-input`}>Customer<b aria-hidden="true"> *</b></label>
      <input id={`${id}-input`} className="input" role="combobox" aria-expanded={open} aria-controls={`${id}-list`}
             aria-autocomplete="list" aria-activedescendant={open && options.length ? optionId(active) : undefined}
             placeholder="Type to search, or create a new customer" value={text} autoComplete="off"
             onChange={(e) => { setText(e.target.value); setOpen(true); setActive(0); if (value) onChange(null); }}
             onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} onKeyDown={onKeyDown} />
      {open && (
        <ul id={`${id}-list`} role="listbox" className="combobox-list" aria-label="Customers">
          {q.isLoading && <li className="muted" role="presentation">Searching…</li>}
          {options.map((opt, i) => (
            <li key={opt.kind === "new" ? "new" : opt.c.id} id={optionId(i)} role="option" aria-selected={i === active}
                className={`combobox-option ${i === active ? "active" : ""} ${opt.kind === "new" ? "create" : ""}`}
                onMouseDown={(e) => { e.preventDefault(); pick(opt); }}>
              {opt.kind === "new"
                ? <>Create new customer{text.trim() ? ` "${text.trim()}"` : ""}</>
                : <><strong>{opt.c.name}</strong> <small className="muted">{opt.c.email}</small></>}
            </li>
          ))}
          {!q.isLoading && !matches.length && <li className="muted" role="presentation">No customer matches.</li>}
        </ul>
      )}
      {value?.mode === "existing" && !open && <small className="muted">{value.email}</small>}
      {errors.client && <small className="error-text" role="alert">{errors.client}</small>}
    </div>
  );
}
