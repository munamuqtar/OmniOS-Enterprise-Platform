# Architecture

OmniOS is a single-company, multi-branch ERP: a React single-page app talking to a Django REST Framework API backed by PostgreSQL. Nginx serves the React build, terminates TLS and proxies `/api/` and `/admin/` to Gunicorn.

```mermaid
flowchart LR
  B["Browser<br/>React + TanStack Query"] -->|HTTPS| N["Nginx<br/>TLS, headers, real visitor IP"]
  CF["Cloudflare Tunnel<br/>(public demo)"] -->|CF-Connecting-IP| N
  N -->|"/api, /admin"| G["Gunicorn<br/>Django REST Framework"]
  G --> P[("PostgreSQL 16")]
  G --> M[("media volume<br/>logos, resumes, receipts")]
  N -->|"/media/logos only"| M
```

## Roles, departments and work areas

There are six roles: Super Admin, HR, Sales Manager, Finance, Project Manager and Employee. Every Employee has a department (`Employee.work_department`: sales, finance, project, hr, other). `User.access` is the set every permission check uses: the user's roles plus the work areas they open, namely `sales` (a Sales Manager or an Employee of the Sales department), `project_team` and `finance_team`. `HasRole.of(...)` checks this set, querysets add "own records" filters for employees (`apps/crm/access.py`: own opportunities, quotations by salesperson, orders of their quotations; own tasks and timesheets), and `/auth/me/` returns `access` and `work_department` so the screens apply the same rules.

- **Creating users**: only a Super Admin assigns the five staff roles. HR may create Employee logins only (`POST /users/` or the Employees form), in its own branches; asking for another role answers 403 with a `role_codes` field error. An Employee always gets its employee record and department in the same transaction.
- **Migration**: `hr/0004_sales_role_to_sales_manager` turned the old Sales role into Sales Manager for branch managers and into Employee (Sales department) for the others, creating a missing employee record; records assigned to them did not change.
- **Quotations** carry a `salesperson` (the logged-in user, set by the server). A Sales Manager of the branch confirms the employees' quotations; a Sales Manager's own quotation is confirmed by a Super Admin; nobody confirms their own.
- **Projects**: only active Project-department employees of the branch can be members or assignees; new tasks need a start date, a deadline (date and time) and estimated hours.

## Request pipeline

Every API request goes through the same layers, in this order:

1. **JWT authentication** (`apps.audit.authentication.AuditJWTAuthentication`), which also puts the user and client IP into the audit context.
2. **A permission class per endpoint** (role checks; Super Admin passes every role check).
3. **Branch scoping** of the queryset (`BranchScopedMixin`): users only ever see rows of their own branches. Records outside them answer 404, not 403, so their existence is not revealed.
4. **Serializer validation** with field-level error messages.
5. **A service function** that applies the business rules inside `transaction.atomic`, locking the rows it changes with `SELECT ... FOR UPDATE`.
6. **Audit entries** (written by model signals on the same saves, so they commit or roll back with the change) and **notifications** (created inside the same transaction).

Responses use one envelope: `{"success", "message", "data", "errors"}`.

## Modules

| App | Responsibility | Main tables |
|---|---|---|
| `organizations`, `branches` | The company and its branches (Mogadishu, Hargeisa, Nairobi in the demo) | `organizations_organization`, `branches_branch` |
| `accounts`, `access_control` | Users, the six roles, branch membership, JWT login | `accounts_user`, `accounts_userrole`, `accounts_userbranch` |
| `crm` | Leads, customers (`Client`), opportunities on a kanban board and their stage history | `crm_lead`, `crm_client`, `crm_opportunity`, `crm_opportunitystagehistory` |
| `sales` | Branch taxes, quotations and approvals, sales orders | `sales_tax`, `sales_quote`, `sales_quoteitem`, `sales_quoteapproval`, `sales_salesorder`, `sales_salesorderline` |
| `projects` | Projects (including hand-overs from confirmed quotations), members, tasks | `projects_project`, `projects_task` |
| `timesheets` | Hours per task, review by the project manager | `timesheets_timesheet` |
| `finance` | Finance orders to invoice, invoices, payments, reconciliation, bank accounts | `finance_financeorder`, `finance_invoice`, `finance_payment`, `finance_bankaccount` |
| `hr` | Employees with logins, working schedule and salary, attendance, time off, expenses, payroll | `hr_employee`, `hr_attendance`, `hr_timeoffrequest`, `hr_expense`, `hr_payslip` |
| `recruitment` | Vacancies, candidates, a seven-stage application pipeline | `recruitment_*` |
| `notifications`, `audit`, `reports` | In-app notifications, the immutable audit log, dashboards | `notifications_notification`, `audit_auditlog` |

The full column reference is generated from the models in [database.md](database.md).

## Sales to cash flow

```mermaid
flowchart LR
  O["Opportunity<br/>New → Qualified → Proposition → Approved"] -->|Approved| C["Customer<br/>created or reused"]
  C --> Q["Quotation<br/>lines, units, branch taxes"]
  Q -->|submit| W{"Sales Manager of the branch<br/>or Super Admin"}
  W -->|reject + reason| Q
  W -->|approve = confirm| H(["One transaction, exactly once"])
  H --> SO["Sales Order"]
  H --> PR["Project (To plan)<br/>hand-over list"]
  H --> FO["Finance Order<br/>To invoice"]
  PR -->|PM takes over and plans| T["Board, tasks, subtasks<br/>and timesheets"]
  FO -->|Create invoice| I["Invoice"]
  T -->|approved hours| I
  I --> PAY["Payments"] --> R["Reconciliation"]
```

- **Kanban moves** call `POST /opportunities/{id}/stage/`. The service validates the move (no skipping forward, Lost needs a reason and is final, an opportunity with a quotation must stay Approved), records who, when, from and to in `crm_opportunitystagehistory`, and the audit signal records the change. On Approved it creates the customer, or reuses one with the same email in the branch, and refuses an email already used in another branch.
- **Activities** (`crm.Activity`, `/api/v1/activities/`) belong to an opportunity and follow its access rules: Sales of the branch and Super Admin. They are scheduled, completed and deleted (planned only) through `crm.services` inside transactions, and audited (create, done, delete). The board prefetches each card's planned activities, so every card shows its next one without extra queries. "Due today" and "overdue" are defined once (`crm.services.due_activities`) and used by the Sales dashboard and by the opportunity filters `activity_due` and `activity_mine`.
- **Stars** are `Opportunity.priority` (0 to 5), changed with `PATCH /opportunities/{id}/`. The board accepts `min_priority`, `priority` and `sort` (`newest`, `stars`, `revenue`), and the column counts and totals follow the filter.
- **Quotation customer**: `POST /quotes/` takes either `client` or `new_customer` (name, email, phone). A new customer is checked for a duplicate email or name in the branch (answered with `existing_customer`, so the form can offer it) and created by `sales.services.create_quote` inside the quotation's transaction, so a failed quotation leaves no customer behind.
- **Confirmation** (`sales.services.approve`) locks the quotation row, checks the approver (a Sales Manager of the branch or a Super Admin, never the author; a Sales Manager's own quotation needs a Super Admin), then `hand_over()` creates the Sales Order (copying the lines with the tax actually applied), the Project and the Finance Order. A `OneToOne` from order to quotation, and from finance order to sales order, makes a second hand-over impossible even under concurrency. Branch project managers and Finance are notified.
- **Totals** are always computed on the server (`apps.core.money.taxed_totals`): each line is taxed at its own rate, a discount is spread over the lines in proportion to their value, and tax is rounded once.
- **Invoices** have an `invoice_source` (`order` or `timesheets`). An order invoice copies the order lines and moves the finance order (and the sales order) to Invoiced. Cancelling that invoice sends the order back to To invoice. The timesheet path is unchanged.
- **Projects.** A hand-over project is created "To plan" without dates (`projects.services.create_handover_project`). `plan_project` (a PM of the branch) sets the planned start and end, moves it to Planned and creates the default stages; until then it cannot start or take tasks (`is_planned`). `ProjectStage` rows are the board columns; the four default ones carry a task status, so `move_task` sets the status when a card enters one, and the status stays what timesheet review and invoicing use (a custom stage keeps the status). Every move writes `TaskStageHistory` and an audit entry. A task's `deadline` (date and time) is required; `due_date` is its local date. Subtasks are tasks with a `parent` (one level, no stage); invoices from timesheets group a subtask's hours under its parent task.
- **Payments and banks.** `finance.services.record_payment` locks the invoice (`select_for_update`) inside `transaction.atomic`, checks the bank account (active, the invoice's branch and currency) and the capacity (never above the balance, counting payments still pending), creates the payment, recalculates the invoice and notifies Finance. A payment counts once it is confirmed or reconciled; rejecting it recalculates the invoice. `BankAccount` stores no balance: `services.with_balance` annotates opening balance plus confirmed and reconciled payments. The payment status of an invoice (`services.payment_status`: unpaid, partial, paid) comes from `amount_paid` and `balance`, separate from the workflow status.
- **Who does what in Finance.** `BankAccountPermission`: Super Admin writes; the Finance role reads accounts and balances of its branches; Finance-department employees (`finance_team`) only call `/bank-accounts/selector/` (id and name). `InvoiceViewSet.register_payment` (`/invoices/{id}/register-payment/`, Finance, Super Admin and Finance employees) calls `services.register_payment`, which locks the invoice, refuses a repeated `idempotency_key` ("already registered") or a paid invoice ("already paid"), and records the payment as confirmed in the same transaction. `PaymentPermission`: Finance employees may create payments through /payments/, which the view saves as Pending; confirm, reject and reconcile need the Finance role. Finance employees may also create an invoice from a finance order (`FinanceOrTeam`).

## HR flow

```mermaid
flowchart LR
  E["HR creates employee<br/>+ Employee login (one transaction)"] --> A["Attendance<br/>check in / out"]
  E --> TO["Time off request"] -->|HR or branch manager| TOD{"Approve / reject"}
  E --> X["Expense (+ receipt, + project)"] -->|project PM or HR| XD{"Approve / reject"} -->|Finance| XR["Reimbursed"]
  TOD -->|approved unpaid days| PS["Payslip draft (HR)"]
  PS -->|HR confirms| PC["Confirmed"] -->|Finance pays (simulated)| PP["Paid → My payslips"]
```

- Late and early flags compare the local check-in and check-out time (`TIME_ZONE`, default `Africa/Mogadishu`) with the employee's working hours, with a 5-minute grace period. Approved leave suppresses them, and a database constraint allows only one open attendance record per employee.
- A payslip's unpaid-leave deduction is the monthly salary divided by the month's working days, times the approved unpaid working days in that month.
- Salary fields are removed from the employee representation unless the viewer is HR, Finance, Super Admin or the employee.

## Security notes

- **Server-side permissions everywhere**: an automated matrix test checks every endpoint for all six roles (200 or 400 for allowed roles, 403 for the others, 401 when anonymous).
- **Files**: only `/media/logos/` is served by Nginx. Resumes (`/candidates/{id}/resume/`) and expense receipts (`/expenses/{id}/receipt/`) are streamed by the API after the role and branch checks. Every other `/media/` path is a 404 in Nginx, and Django in development serves only logos.
- **Real client IP**: Nginx takes `CF-Connecting-IP` only from local hops (where cloudflared runs) and forwards it as `X-Forwarded-For`, so the login limit (5 per minute) and the audit log work per visitor.
- **Account safety**: a Super Admin cannot deactivate themselves or remove their own Super Admin role, and the last active Super Admin cannot be removed. HR can reset passwords and deactivate only logins whose only role is Employee, in its own branches.

## Known limitations

- **Hosting**: the public demo is a temporary Cloudflare Tunnel from the developer's computer. It is online only while that computer and the tunnel run, and a restarted tunnel gets a new address. The same Compose stack deploys to a VPS ([deployment.md](deployment.md)).
- **Testing**: browser checks and the README screenshots run in Chromium only (Playwright); Firefox and Safari are not tested automatically.
- **API schema**: drf-spectacular cannot describe nine plain `APIView`s (the six dashboards, `/auth/me/`, `/auth/logout/`, the user lookup), so they are missing from [openapi.yml](openapi.yml). They work, and the dashboards are described in the README.
- **Startup**: the entrypoint calls a `create_admin` command, which is not included, when both `ADMIN_USERNAME` and `ADMIN_PASSWORD` are set; leave `ADMIN_PASSWORD` empty and use `seed_demo`.
- **Passwords**: Employee logins set by HR or a Super Admin need only 3 characters (`apps/accounts/passwords.py`), a demo convenience; staff roles keep Django's validators. No self-service reset.
- **Money is simulated**: payments, reimbursements and paid payslips move no money; there is no gateway, bank feed, statement import, transfer between accounts, taxes or social security. Bank balances are computed from invoice payments only.
- Single company; amounts in different currencies are reported side by side and never converted.
- Numbers (quotation, order, invoice, payment, project) use "last number plus one": fine at this scale, but they could collide under heavy simultaneous writes (the unique constraint then rejects the second request).
- Activities: a due date and time (`due_at`), no reminders; done activities are history and cannot be deleted.
- Kanban: one step forward at a time; Lost is final; at most 200 cards are drawn per column (the counts and totals still include every card).
- A confirmed quotation cannot be revised; corrections need a new quotation. A quotation needs a real customer before it can be confirmed.
- Hand-over projects start "To plan" with no manager and no dates; they cannot start or take tasks until a PM plans them. The finance order shows the sales order's lines instead of keeping its own copy.
- Project boards: the four default stages carry the task status and cannot be deleted; subtasks are one level deep and have no stage.
- Attendance: one schedule per employee (no shifts, no split days), server clock in one time zone (`TIME_ZONE`); the screens show times in the viewer's browser time zone.
- Leave: fixed yearly entitlements (Annual 21, Sick 10, Other 5), no carry-over, accrual, half days or public holidays.
- Each user has one role; the Employee role is not combined with others. The branch manager field is used only for time-off decisions.
- Finance-department employees create invoices from finance orders and register payments (confirmed at once; Pending through `/payments/`), but do not see bank balances, reconcile or reject payments, reimburse expenses or pay payslips.
- Notifications are in-app only and refresh every 60 seconds. Tokens are kept in browser storage (a strict Content-Security-Policy reduces the XSS risk). The audit log records changes, not reads.
