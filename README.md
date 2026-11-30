# OmniOS Enterprise Platform

A multi-branch enterprise management platform, built for the OmniTeckno Individual Full-Stack Development Challenge. One system manages employees and recruitment, CRM and sales quotations, projects and timesheets, invoices and payments, with role-based access and strict branch isolation. It is a working system, not only screens: every record lives in PostgreSQL, every business rule is enforced on the server, and financial transactions are simulated.

![Executive dashboard](docs/screenshots/02-dashboard.png)

## Live demo and deployment status

| | |
|---|---|
| **Live URL** | _paste the https://....trycloudflare.com link here when the tunnel is running_ |
| **Video walkthrough** | _paste the video link here_ |
| **Repository** | https://github.com/munamuqtar/OmniOS-Enterprise-Platform |

> **The live link works only while the developer's computer is on.** It is a temporary Cloudflare Tunnel address, not a hosted server. If the link does not open, the machine or the tunnel is off; the video walkthrough and the [screenshots](#13-screenshots) show the same system, and the quick start below runs it on any Linux machine in a few minutes. A new tunnel gets a new address, so the link above is updated whenever the tunnel is restarted.

- **How this submission runs:** the full stack (PostgreSQL, Django REST Framework behind Gunicorn, Nginx serving the React build) runs with Docker Compose in the developer's Linux environment (WSL2 Ubuntu). It is made reachable from the internet through a free Cloudflare Tunnel, which provides the public HTTPS address. The developer has no rented server and no domain, so the address is temporary and is only online while the machine and the tunnel are running. It is not a permanent VPS deployment.
- **Demo sign-in:** any account from [Seed data and test accounts](#7-seed-data-and-test-accounts), for example `admin` with the password `OmniOS#Demo2026`.
- **Without the tunnel:** the same stack runs at https://localhost (self-signed certificate, accept the browser warning), or in development mode at http://localhost:5173.
- **On a real server:** the same files deploy to any Ubuntu VPS. Pointing a domain at it and running the certbot step gives a trusted Let's Encrypt certificate. The commands are in [docs/deployment.md](docs/deployment.md).

## 1. What the system does

Six roles (Super Admin, HR, Sales Manager, Finance, Project Manager, Employee) work through one connected workflow. Every Employee belongs to a department (Sales, Finance, Project, HR or Other), and the department decides which work they do:

**Opportunity (kanban) → approved → customer → quotation with branch taxes → manager confirmation → sales order + project hand-over + finance order → invoice → payment reconciliation**

The original path (lead → qualification → client → quotation → project and tasks → timesheets → invoice from approved hours) still works alongside it.

| Feature | What it covers |
|---|---|
| F01 Company, branches and branding | Organization (name, code, contact details, status, logo), branches with a code, manager and status. The company name and logo saved in Settings > Organization are the branding: they show on the login page, in the sidebar and in the browser tab right after saving, and across sign-in and sign-out |
| F02 User provisioning | Users, the six roles, branch access, department for Employees, activate and deactivate, password rules (strong for staff roles; at least 3 characters for Employee logins, a demo convenience) |
| F03 Employees with a login | HR creates the employee and the Employee login in one step (username, a password of at least 3 characters, department, branch), working hours (start, end, hours per day, working days) and salary; HR resets passwords and activates or deactivates logins |
| F03b Attendance | Check in and out (one open record), worked hours from the server, late and early flags from the working hours, suppressed on approved leave; HR list with filters and a monthly summary |
| F03c Time off | Annual, Sick, Unpaid, Other; working days counted, no overlaps, yearly balance per type; HR or the branch manager approves or rejects with a reason |
| F03d Expenses | Date, category, amount, currency, description, optional receipt (PDF or image, 2 MB) and optional project; the project's PM or HR approves, Finance reimburses |
| F03e Payroll | Payslip per employee per month: base salary, allowances, deductions, unpaid-leave deduction, net pay on the server; HR confirms, Finance pays (simulated); employees see My payslips |
| F04 Recruitment | Vacancies, candidates with resumes, a seven-stage pipeline, interviews, notes |
| F05 Customers and leads | Leads, activities, qualification, atomic conversion to a customer with duplicate checks; Sales > Customers with linked opportunities and quotations |
| F06 Opportunities (CRM kanban) | Drag-and-drop board New, Qualified, Proposition, Approved (Lost is an action with a reason); contact details, expected revenue, column counts and totals; every move validated, recorded in the stage history and the audit log; Approved creates or reuses the customer |
| F06b Activities and stars | Activities on an opportunity (call, email, meeting, to-do; summary, due date and time, assignee from the branch's Sales users), managed from a popover on each kanban card and list row: schedule, mark done, delete planned ones. The card shows the icon of the next planned activity (a clock when none), red when overdue, with its due date and time as a tooltip. The Sales dashboard's "activities due today / overdue" cards open the opportunities that have one. A 0 to 5 star rating on the card and in the detail, saved at once and keyboard accessible; the board filters and sorts by stars |
| F07 Quotations | Salesperson recorded by the server (the signed-in Sales user); customer (search the branch's customers or create a new one in the same form, with duplicate checks; it is created in the same transaction as the quotation), expiration date, lines with unit and branch tax, server-side totals (untaxed, tax, total); Draft, Waiting approval, Confirmed, Rejected with reason, Expired; a Sales Manager of the branch or a Super Admin confirms, never their own |
| F07b Sales orders, customers and hand-over | Sales > Orders and Sales > Customers (with each customer's opportunities and quotations, and "New quotation" or "Quote it" from there). Confirming a quotation hands over automatically, in one transaction and exactly once: the sales order, a project "To plan" (no dates) for the PMs to take over and plan, and a finance order "To invoice"; branch PMs and Finance are notified |
| F07c Taxes per branch | Super Admin manages taxes for every branch; Sales picks active taxes of its own branch; lines keep the tax name and rate used |
| F08 Projects and tasks | Plan a handed-over project (planned start and end, required before it can start or take tasks), members, status workflow, progress, reports. Each project has a kanban board of stages (To do, In progress, Review, Done, plus stages the PM adds, renames, reorders and deletes) with drag and drop and a stage menu on each card. Tasks have a deadline with a time inside the planned dates (after the end only if the PM confirms), a Project-department assignee of the branch, estimated hours against hours logged in approved timesheets, and one level of subtasks with a done box and progress ("2/5") |
| F09 Timesheets | Daily limits, submit, review, reject with reason, correct and resubmit |
| F10 Invoices and payments | Invoices from a finance order or from approved timesheets (never billed twice), partial payments, reconciliation. Every payment names the bank account that received it (same branch and currency as the invoice), and overpaying is never allowed. Each invoice shows its payment status, Unpaid, Partial or Paid, with the paid amount and the balance, computed on the server; the invoice list filters by it. "Register payment" on an Unpaid or Partial invoice (and "Pay in full" on its row) records and confirms the payment in one step: amount (defaults to the balance, never above it), date, method, bank account, optional reference and note; it is idempotent, so a double click never pays twice |
| F10b Bank accounts | Finance > Accounts: bank accounts per branch ("My Bank", "Salaam Bank"; name, number, currency, opening balance, active). Only a Super Admin creates, edits or deactivates them. The balance is the opening balance plus confirmed payments into the account, computed from the payments, with a transaction list per account. The Finance role sees the accounts and balances of its branches; Finance employees only pick a bank in the payment form and never see balances |
| F11 Dashboards | Executive, HR (headcount, present today, pending time off and expenses), personal (hours this week, open tasks, leave balance), Sales (pipeline value by stage, confirmed orders), Projects (projects to plan, tasks by stage and by employee, overdue tasks) and Finance (orders to invoice, outstanding balance, Unpaid / Partial / Paid invoices, and the money in each bank for the Finance role and Super Admin), live from the database. Every count or money card is a link to the list behind it, already filtered (and in the selected branch), and that list shows the same count or total |
| F12 Notifications and audit | In-app notifications and an immutable audit log with before and after values |

## 2. Technology

| Layer | Technology |
|---|---|
| Frontend | React, React Router, TanStack Query, Axios, Vite, Vitest |
| Backend | Python, Django, Django REST Framework, SimpleJWT, drf-spectacular |
| Database | PostgreSQL 16 |
| Serving | Gunicorn, Nginx (TLS), Docker Compose, Cloudflare Tunnel for the public demo link |

## 3. Architecture

```mermaid
flowchart LR
  U["Browser<br/>React app"] -->|HTTPS| N["Nginx<br/>TLS, security headers, static files"]
  N -->|"/api and /admin"| G["Gunicorn<br/>Django REST Framework"]
  N -->|"React build"| U
  G --> P[("PostgreSQL")]
```

Every API request passes through the same layers: JWT authentication, a role permission class, branch scoping of the data, serializer validation, then a service layer that applies the business rules inside a database transaction. Audit entries and notifications are written in the same transaction as the change.

```mermaid
flowchart LR
  O["Opportunity<br/>kanban"] -->|Approved| C[Customer] --> QU["Quotation<br/>lines and taxes"] --> AP{"Sales Manager<br/>of the branch"}
  AP -->|rejected| QU
  AP -->|confirmed| SO["Sales order"]
  SO --> PR["Project To plan<br/>PM plans, board, tasks"]
  SO --> FO["Finance order<br/>To invoice"] --> IN[Invoice]
  PR --> TS[Timesheets] -->|approved hours| IN
  IN --> PA[Payment] --> RE[Reconciliation]
```

The database design, with a full column reference generated from the models, is in [docs/database.md](docs/database.md). The modules, flows, security notes and known limitations are in [docs/architecture.md](docs/architecture.md); request examples for every new flow are in [docs/api-examples.md](docs/api-examples.md); the demo data is described in [docs/sample-data.md](docs/sample-data.md). `sh scripts/make_docs.sh` regenerates the database reference and [docs/openapi.yml](docs/openapi.yml).

### Project structure

```
backend/
  config/                 settings, URLs, WSGI
  apps/
    accounts/ access_control/ organizations/ branches/    users, roles, company, branches
    hr/ recruitment/ crm/ sales/                           people and sales
    projects/ timesheets/ finance/                         delivery and money
    notifications/ audit/ reports/ core/                   notifications, audit log, dashboards, shared code
frontend/
  src/app/                router, guards, auth provider, screen map
  src/components/         layout, sidebar, tables, forms, modals
  src/pages/              one folder per module
  src/hooks/ utils/ services/api/
docs/                     architecture, database reference, deployment guide, API schema and examples, sample data
docs/screenshots/         the README screenshots (scripts/e2e/screenshots.mjs)
scripts/                  make_docs.sh, and the Playwright browser checks in e2e/
docker-compose.yml        PostgreSQL, backend and Nginx
```

## 4. Quick start with Docker (any Linux machine)

Requirements: Docker with Compose.

```bash
git clone <repository-url> omnios && cd omnios
cp .env.example .env            # then edit it: SECRET_KEY, DB_PASSWORD and the host names
mkdir -p deploy/certs
openssl req -x509 -nodes -newkey rsa:2048 -days 30 -subj "/CN=localhost" \
  -keyout deploy/certs/privkey.pem -out deploy/certs/fullchain.pem
docker compose up --build -d
docker compose run --rm backend python manage.py seed_demo --force      # demo data and logins
```
Open https://localhost and accept the warning for the self-signed certificate (a local certificate only; it is not needed when you share the app through the tunnel). To share it publicly without a domain or server, see Option C in [docs/deployment.md](docs/deployment.md), which also covers a real Let's Encrypt certificate for a server with a domain.

## 5. Local development

```bash
# database (once)
sudo -u postgres psql -c "CREATE USER omnios_user WITH PASSWORD 'change_me_strong' CREATEDB;" \
                      -c "CREATE DATABASE omnios_db OWNER omnios_user;"

# backend (http://localhost:8000)
cd backend && python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
# create backend/.env with the variables below (DEBUG=True, DB_HOST=localhost)
python manage.py migrate && python manage.py seed_roles
python manage.py seed_demo           # optional demo data
python manage.py runserver

# frontend (http://localhost:5173, use localhost and not 127.0.0.1)
cd frontend && npm install && npm run dev
```

## 6. Environment variables

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Django secret. At least 50 characters when `DEBUG=False`. |
| `DEBUG` | `True` for development only. |
| `ALLOWED_HOSTS` | Comma-separated host names. Include `localhost` (used by the health check). |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection. |
| `CORS_ALLOWED_ORIGINS` | Browser origins allowed to call the API (development). |
| `CSRF_TRUSTED_ORIGINS` | Origins trusted for the Django admin over HTTPS. |
| `NUM_PROXIES` | Proxies in front of Django (1 behind Nginx). Used by the login rate limit. |
| `SECURE_SSL_REDIRECT` | Redirect HTTP to HTTPS in production. |
| `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Reserved for a `create_admin` command, which is not part of this submission. **Leave `ADMIN_PASSWORD` empty**: the container entrypoint calls `create_admin` when both `ADMIN_USERNAME` and `ADMIN_PASSWORD` are set, and the backend would then fail to start. Use `seed_demo`. |
| `TIME_ZONE` | Local time zone for attendance (late and early flags). Defaults to `Africa/Mogadishu`. |
| `VITE_API_URL` (frontend) | API base URL. `/api/v1` in Docker, `http://localhost:8000/api/v1` in development. |

Secrets are never stored in the source code: `.env` is git-ignored, and `.env.example` shows the shape.

## 7. Seed data and test accounts

```bash
python manage.py seed_roles                                   # the six official roles (safe to repeat)
python manage.py seed_demo                                    # fictional data and one login per role
```
`seed_demo` builds its data through the same service functions as the API, so history, totals and statuses are consistent. It refuses to run when `DEBUG=False` unless you pass `--force`. Use it on demo systems only.

Demo logins (password for all: `OmniOS#Demo2026`). Every branch has a Sales Manager, a Project Manager, Finance, HR and employees in the Sales, Finance and Project departments; Mogadishu has the most.

| Username | Role (department) | Branch |
|---|---|---|
| `admin` | Super Admin | all |
| `hr` | HR | Mogadishu |
| `sales_manager` | Sales Manager (confirms the team's quotations; branch manager for time off) | Mogadishu |
| `sales`, `sales2` | Employee (Sales) | Mogadishu |
| `finance` | Finance | Mogadishu |
| `finance_clerk` | Employee (Finance) | Mogadishu |
| `pm` | Project Manager | Mogadishu |
| `employee` | Employee (Project) | Mogadishu |
| `hr_hargeisa`, `sm_hargeisa`, `finance_hargeisa`, `pm_hargeisa` | HR, Sales Manager, Finance, Project Manager | Hargeisa |
| `sales_hargeisa`, `clerk_hargeisa`, `dev_hargeisa` | Employees (Sales, Finance, Project) | Hargeisa |
| `hr_nairobi`, `sm_nairobi`, `finance_nairobi`, `pm_nairobi` | HR, Sales Manager, Finance, Project Manager | Nairobi |
| `sales_nairobi`, `clerk_nairobi`, `dev_nairobi` | Employees (Sales, Finance, Project) | Nairobi |

The demo data fills every screen: two weeks of attendance with late and early days, time off and expenses in every status, activities with a date and time on the kanban cards (two later today, one overdue, one done), star ratings, a quotation whose customer was created in the form, last month's payslips confirmed and mostly paid with an unpaid-leave deduction, this month's drafts, opportunities in every kanban column (and one lost), quotations in every status, three confirmed quotations with their orders (one waiting in Finance > Orders and in the PM hand-over list, one invoiced and fully paid), two projects to plan, a planned project with its board (a "Testing" stage), deadlines with times and subtasks, "My Bank" and "Salaam Bank" in every branch, invoices that are Unpaid, Partial and Paid, taxes for all three branches, and the timesheet-based project and invoices.

## 8. API documentation and authentication

- **Swagger UI:** `/api/v1/docs/`. **OpenAPI schema:** `/api/v1/schema/`, exported to [docs/openapi.yml](docs/openapi.yml).
- All endpoints are under `/api/v1/`. Responses use one envelope: `{ "success": true, "message": "OK", "data": {}, "errors": null }`. Errors return `success: false`, a message and field-level `errors` (400 validation, 401 not signed in, 403 not allowed, 404 not found or outside your branches, 429 too many attempts).
- **Authentication:** JWT. `POST /auth/login/` returns an `access` token (30 minutes) and a `refresh` token (1 day, rotated, and revoked on logout). Send `Authorization: Bearer <access>`. `POST /auth/refresh/`, `POST /auth/logout/` and `GET /auth/me/` complete the flow. The API uses header tokens, not cookies, so it is not exposed to CSRF. The Django admin uses sessions with CSRF protection.

## 9. Roles and permissions

There are six roles: **Super Admin, HR, Sales Manager, Finance, Project Manager and Employee**. Only a Super Admin creates users with the first five (Settings > Users). Employees are created by a Super Admin or by HR (HR creates the employee together with the login and gives them a department); HR cannot create any other role (403 with a field error). Every Employee has a department, which decides their work:

- **Sales employees** work in CRM and Sales on **their own** opportunities (with activities and stars) and quotations; every quotation records its salesperson. The **Sales Manager** manages the Sales department of the branch: he sees the whole branch and confirms (or rejects with a reason) the employees' quotations. Nobody confirms their own; a Sales Manager's own quotations are confirmed by a Super Admin.
- **Project employees** get tasks from the **Project Manager** of the branch (assignee, start, deadline with a time, estimated hours) and see only their own tasks, subtasks and timesheets.
- **HR** and **Other** department employees use the self-service menu only (profile, attendance, time off, expenses, payslips, notifications).
- **Finance employees** read the branch's finance orders, invoices and payments, create invoices from orders to invoice, and register payments on invoices with "Register payment" or "Pay in full" (confirmed at once, choosing the bank; a payment sent to `/payments/` instead stays Pending). They do not see bank accounts or balances, and they do not reconcile or reject payments, reimburse expenses or pay payslips. The **Finance** role confirms, rejects and reconciles payments, issues and cancels invoices, creates timesheet invoices, sees the bank balances of its branches, reimburses expenses and pays payslips. Only a **Super Admin** manages bank accounts.

The backend enforces all of this on every request (permission classes and querysets, by role, department and branch); the screens only mirror it.

| Area | Super Admin | HR | Sales Manager | Sales employee | Finance | Finance employee | Project Manager | Project employee |
|---|---|---|---|---|---|---|---|---|
| Organization, branches, taxes | Yes | – | Taxes: read active, own branch | Taxes: read active, own branch | – | – | – | – |
| Users with staff roles | Create, edit | – | – | – | – | – | – | – |
| Employees and their logins | Yes | Create and manage, own branches (Employee role only) | Read | Own profile | Read | Own profile | Read | Own profile |
| Salary fields | Yes | Yes | – | Own | Yes | Own | – | Own |
| Attendance, time off, expenses, payslips (own) | Yes | All in branch | Own | Own | Own | Own | Own | Own |
| Time-off decisions | Yes | Yes (not own) | As branch manager | – | – | – | – | – |
| Expense approval / reimbursement | Yes | Approve non-project | – | – | Reimburse | – | Approve own projects' | – |
| Payroll | Yes | Generate, edit, confirm | – | – | Pay (simulated) | – | – | – |
| Recruitment | Yes | Yes | – | – | – | – | – | – |
| Leads | Yes | – | Yes | Yes | – | – | – | – |
| Opportunities, activities, stars | Yes | – | Whole branch | Own | – | – | – | – |
| Customers | Yes | – | Manage | Manage | Read | – | Read | – |
| Quotations | Yes | – | Whole branch | Own (salesperson) | Read | – | – | – |
| Quotation confirmation | Yes (also a Sales Manager's own) | – | Employees' quotations of the branch | – | – | – | – | – |
| Sales orders | Read | – | Whole branch | Own | Read | – | Read | – |
| Finance orders, invoices, payments | Yes | – | Invoices: read | – | Manage | Read; invoices from orders; register payments (confirmed at once; payments sent to /payments/ stay Pending); no reconcile or reject | Invoices of own projects | – |
| Bank accounts and balances | Manage | – | – | – | Read (own branches) | Bank selector only (no balances) | – | – |
| Projects, hand-overs, tasks | Yes | – | Read | – | Projects: read | – | Manage the branch: plan, stages, tasks, subtasks | Own tasks (move between default stages, tick own subtasks) |
| Timesheets | Yes | Read | – | Own | Approved only | Own | Review | Own |
| Dashboards | All | HR (headcount by department) | Sales: team pipeline, quotations to confirm | Sales: own figures | Finance, with bank balances | Finance, without bank balances | Projects: tasks by employee, overdue | My work |
| Audit logs | Yes | HR modules | – | – | Finance module | – | Project modules | – |

## 10. Security controls

| Control | How |
|---|---|
| Server-side authorization | A permission class on every endpoint, verified for all six roles on every endpoint by an automated permission-matrix test |
| Branch isolation | Every query is scoped to the user's branches, and creating records in another branch is refused. Dashboards, search and reports follow the same rule |
| Authentication | JWT with short-lived access tokens, rotated and blacklisted refresh tokens, deactivated users blocked immediately |
| Passwords | Hashed (PBKDF2), never logged or audited. Strength-validated (similarity, length, common, numeric) for every login, except Employee logins set by HR or a Super Admin: those need at least 3 characters (see Known limitations) |
| Brute-force protection | Login limited to 5 attempts per minute per visitor (Nginx takes the real address from Cloudflare's `CF-Connecting-IP`, trusted only from the local tunnel hop), plus general API rate limits |
| Input validation | DRF serializers plus service-layer business rules, with useful field errors |
| Transport and headers | HTTPS redirect, HSTS, CSP, X-Frame-Options, nosniff (Nginx and Django). The public demo gets HTTPS from Cloudflare; a server uses Let's Encrypt |
| Audit trail | Immutable log of changes with previous and new values, user, branch and IP |
| Secrets | Environment variables only, nothing in the repository |
| Uploads | Resume, receipt and logo type and size limits, upload size caps in Django and Nginx. Only logos are served publicly; resumes and receipts are downloaded through the API after a role and branch check, and any other `/media/` path returns 404 |
| SQL injection | ORM only, no raw SQL |

## 11. Testing

```bash
cd backend && source venv/bin/activate && python manage.py test apps     # 355 backend tests
cd frontend && npm test                                                   # 171 frontend tests
# Browser checks in Chromium (Playwright Docker image), against a seeded test stack, not production:
ADMIN_PASS=... scripts/e2e/run.sh branding.e2e.mjs https://localhost      # renames the organization, uploads a logo
ADMIN_PASS=... scripts/e2e/run.sh dashboards.e2e.mjs https://localhost    # read only: every dashboard card vs its list
ADMIN_PASS=... scripts/e2e/run.sh employees.e2e.mjs https://localhost     # creates an employee with "123", resets it, no Org. unit
ADMIN_PASS=... scripts/e2e/run.sh activities.e2e.mjs https://localhost    # schedules an activity from a kanban card
ADMIN_PASS=... scripts/e2e/run.sh banks.e2e.mjs https://localhost         # admin creates a bank, clerk pays into it, manager confirms
ADMIN_PASS=... scripts/e2e/run.sh projects.e2e.mjs https://localhost      # quotation confirmed, PM plans, stage, task, subtasks, My tasks
ADMIN_PASS=... scripts/e2e/run.sh register_payment.e2e.mjs https://localhost  # finance pays an unpaid invoice in full; badge Paid
cd frontend && npm run lint && npm run build                              # ESLint and the production build
```
The browser checks run in Chromium only (see Known limitations). The README screenshots are taken by `scripts/e2e/screenshots.mjs` in the same image (see [Screenshots](#13-screenshots)).
Backend tests cover authentication, a permission matrix for every endpoint and every role and department (Sales Manager, Sales, Finance and Project employees), the Sales-role migration, who may create which role, branch isolation, lead qualification and conversion, quotation approval, project and task rules, timesheet review, invoice and payment rules, validation, audit, notifications, dashboards, two end-to-end tests that run the whole workflow through the API (lead to payment via timesheets, and kanban opportunity to confirmed quotation, order, project, finance order, invoice and reconciled payment), data-migration tests for the new opportunity stages, activity due dates becoming date and time, default bank accounts, project stages and task deadlines, project planning, stages and moves, task deadlines and assignees, subtasks, opportunity activities (permissions, branch isolation, date-and-time validation, audit, due today and overdue), the star rating (0 to 5, audit, board sort and filter), quotations with a new customer (success, rollback on invalid lines or a failure inside the transaction, duplicates), the HR rules (login created with the employee, attendance flags, time-off overlaps and balances, expense approval routing and protected receipts, payroll with unpaid leave, and acceptance scenario 5 end to end), a test that `seed_demo` builds consistent data, the list filters behind the dashboard cards, and a consistency test that follows every dashboard card's link as the same user and checks the list count or total equals the card. Frontend tests cover login, role- and department-based navigation (the exact menu of each), the Users form and the department selector, the kanban board (drag and drop, stage menu, lost reason, server errors, stars, next activity), the star control (mouse and keyboard), the activity popover (opening, Escape and outside click, keyboard, scheduling a call with a time, the card icon, no drag or card opening from the icon), the Plan project form, the project board (drag and drop, stage menu, stages dialog), the task form and subtasks, the quotation customer combobox (search, create new, duplicate offer), route guards, forms and validation errors, loading and empty states, pagination and approval dialogs, the dashboard card links (route, filters, branch, keyboard, permissions), lists opened from a link (filters, summary, totals, clear filters), and branding that updates after saving the Organization form, across sign-in and sign-out.

## 12. Branding and interface

The interface follows the OmniTeckno identity: the official logo on the login page, sidebar and browser tab, and a consistent set of colors, buttons, icons and components defined once (colors are CSS variables at the top of `frontend/src/styles/app.css`). The layout is responsive for desktop, tablet and mobile, with labelled form fields and keyboard-friendly controls. The references used were www.omniteckno.com and www.omnios.us.

## 13. Screenshots

Taken with Playwright in Chromium (desktop 1440 x 900, device scale factor 1) on a freshly seeded database, signed in as `admin`, by `scripts/e2e/screenshots.mjs`. To take them again on a seeded stack:
`docker run --rm --network host -e ADMIN_PASS=... -v "$PWD/scripts/e2e":/e2e -v "$PWD/docs/screenshots":/out -w /e2e mcr.microsoft.com/playwright:v1.56.1-noble node screenshots.mjs https://localhost /out`

| # | Screen | |
|---|---|---|
| 01 | Login (company name and logo from Settings > Organization) | [01-login.png](docs/screenshots/01-login.png) |
| 02 | Executive dashboard (every card opens its filtered list) | [02-dashboard.png](docs/screenshots/02-dashboard.png) |
| 03 | CRM kanban (stages, stars, next activity on each card) | [03-crm-kanban.png](docs/screenshots/03-crm-kanban.png) |
| 04 | Quotation form (new or existing customer, lines, branch taxes) | [04-quotation-form.png](docs/screenshots/04-quotation-form.png) |
| 05 | Sales orders | [05-orders.png](docs/screenshots/05-orders.png) |
| 06 | Project board (default stages and a "Testing" stage, deadlines, subtasks) | [06-project-board.png](docs/screenshots/06-project-board.png) |
| 07 | HR: new employee with a login | [07-hr-employee-form.png](docs/screenshots/07-hr-employee-form.png) |
| 08 | Attendance (late and early flags) | [08-attendance.png](docs/screenshots/08-attendance.png) |
| 09 | Time off | [09-time-off.png](docs/screenshots/09-time-off.png) |
| 10 | Expenses | [10-expenses.png](docs/screenshots/10-expenses.png) |
| 11 | Payroll | [11-payroll.png](docs/screenshots/11-payroll.png) |
| 12 | Finance invoices (Unpaid, Partial, Paid; Pay in full) | [12-finance-invoices.png](docs/screenshots/12-finance-invoices.png) |
| 13 | Settings > Organization (the branding) | [13-settings-organization.png](docs/screenshots/13-settings-organization.png) |

<p>
<img src="docs/screenshots/03-crm-kanban.png" width="49%" alt="CRM kanban">
<img src="docs/screenshots/06-project-board.png" width="49%" alt="Project board">
<img src="docs/screenshots/04-quotation-form.png" width="49%" alt="Quotation form">
<img src="docs/screenshots/12-finance-invoices.png" width="49%" alt="Finance invoices">
<img src="docs/screenshots/07-hr-employee-form.png" width="49%" alt="HR employee form">
<img src="docs/screenshots/11-payroll.png" width="49%" alt="Payroll">
</p>

## 14. Known limitations

**Hosting and testing**
- The public demo runs on a temporary Cloudflare Tunnel from the developer's computer: it is online only while that computer and the tunnel are running, and a restarted tunnel gets a new address. There is no permanent server or domain; [docs/deployment.md](docs/deployment.md) shows how the same stack goes on a VPS.
- Browser checks (Playwright) and the screenshots run in Chromium only; Firefox and Safari were not tested automatically. The frontend unit tests run in jsdom.
- The OpenAPI schema leaves out nine views that drf-spectacular cannot describe automatically: the six dashboards, `/auth/me/`, `/auth/logout/` and the user lookup. They work and are shown in [docs/api-examples.md](docs/api-examples.md) where relevant.
- The `ADMIN_USERNAME` / `ADMIN_PASSWORD` variables call a `create_admin` command that is not included; leave `ADMIN_PASSWORD` empty and use `seed_demo` (see Environment variables).

**Security and accounts**
- Employee passwords may be as short as 3 characters (a demo convenience, so evaluators can create and try logins quickly); staff roles keep the strong policy. Production should enforce the strong policy for everyone.
- There is no self-service password reset ("Forgot password?" explains it): a Super Admin resets passwords, and HR resets Employee logins. HR can reset and deactivate only logins whose only role is Employee, in its own branches.
- Tokens are kept in browser storage, which would be exposed by an XSS flaw. A strict Content-Security-Policy reduces that risk.
- The audit log records changes, not reads. The login rate limit is per visitor IP address.
- Demo accounts and demo data exist for evaluation only; every demo login shares one password.

**Money**
- Payments are simulated records. There is no payment gateway, and "paid" payslips move no money.
- Bank balances are computed from these simulated payments (opening balance plus confirmed and reconciled payments into the account); there is no bank feed, statement import or transfer between accounts, and no currency conversion. Only payments into invoices reach a bank; expense reimbursements and payslip payments do not.
- "Register payment" confirms the payment at once, also for Finance employees; a payment sent to `/payments/` by a Finance employee starts as Pending. Reconciling and rejecting stay with the Finance role.
- A timesheet invoice covers one project at one hourly rate, with lines grouped per task. Amounts in different currencies are reported separately and never converted. Draft invoices are recreated rather than edited in the screens.
- Quotation discounts are spread over the lines in proportion to their value before tax.
- The finance order shows the sales order's lines (it does not keep its own copy). Cancelling an order invoice puts the order back to To invoice.
- Invoice, payment and project numbers use "last number plus one", which is fine at this scale but could collide under heavy simultaneous writes (the unique constraint then rejects the second request).

**Sales and CRM**
- Quotations are confirmed by a Sales Manager of the quotation's branch or by a Super Admin. Nobody confirms their own; a Sales Manager's own quotations are confirmed by a Super Admin.
- A confirmed quotation becomes an order and cannot be revised; corrections go on a new quotation. A quotation needs a real customer to be confirmed (a lead must be converted first).
- A customer typed into a quotation form needs a name, an email and a phone; a duplicate email or name in the branch is refused and the existing customer is offered instead. It can only be created with a new quotation, not while editing one.
- Kanban moves go one stage forward at a time (moving back is allowed). Lost is final. An opportunity with a quotation stays Approved.
- Activities have no reminders (they show on the card and on the Sales dashboard). "Due today" means due later today; once the time has passed an activity counts as overdue. Done activities cannot be deleted or reopened; lost opportunities take no new activities.

**Projects**
- A hand-over project starts as "To plan" with no manager and no dates; a PM of the branch takes it over and plans it (planned start and end). It cannot be started or receive tasks until it has both dates, and it cannot be started without a manager.
- New tasks need a start date, a deadline (date and time) and estimated hours; tasks created before these rules may have no estimate.
- Board stages: the four default stages stand for the task statuses and can be renamed but not deleted; a stage the PM adds keeps the task's status (only the PM moves cards into or out of it). Subtasks are one level deep and have no stage. Closing a task with open subtasks closes them too, after the PM confirms.
- Employees log time against tasks assigned to them.

**HR**
- Attendance has a 5-minute grace period before an employee counts as late. The working day has one start and end time (no split shifts) and one schedule for the whole week. Check-in uses the server clock in `TIME_ZONE`, while the screens show times in the viewer's browser time zone (the same thing for people in that zone).
- Leave balances are per calendar year with fixed entitlements (Annual 21, Sick 10, Other 5 days; Unpaid has no limit and is deducted from pay). There is no carry-over, accrual or public-holiday calendar. Half days are not supported.
- Payroll is a simulation: one monthly salary per employee, a daily rate of salary divided by that month's working days for unpaid leave, no taxes or social security. A payslip is recalculated when it is confirmed, so leave approved after the draft is included.
- A branch manager decides on time off from the Time off page (reachable at /hr/time-off); it is not in the Sales sidebar. The branch manager (Branch.manager) is used only for time off.
- A hired candidate is not turned into an employee automatically. An interview time is set when the application moves to that stage and cannot be changed afterwards.

**Roles and settings**
- Each user has one role. The Employee role cannot be combined with other roles, and an Employee belongs to exactly one branch and one department. The older organizational unit (Engineering, HR, ...) is no longer shown on employees; it stays in the database and API (optional) and is still used by recruitment vacancies.
- Roles and branch access are assigned through the user form. There are no separate user-role endpoints and no Roles screen, because the six roles are fixed.
- "Limited" access in the specification is implemented as: HR reads timesheets and HR-module audit entries (no drafts), Finance reads approved timesheets only, Sales Managers and Project Managers read invoices (Project Managers only for their own projects).
- Organization and branch settings are managed through the Organization and Branches screens; there is no separate global system-settings page. Notifications are in-app only and refresh every 60 seconds.
