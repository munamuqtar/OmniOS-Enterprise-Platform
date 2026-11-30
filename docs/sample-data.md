# Sample data (`seed_demo`)

`python manage.py seed_demo` fills an empty database with fictional data so every screen has something to show. It refuses to run when `DEBUG=False` unless you pass `--force`, does nothing if the `admin` account already exists, and builds the data through the same service functions as the API. History, totals, hand-overs, audit entries and notifications are therefore as real as if people had clicked through the screens. A test (`apps.core.test_seed`) checks that it runs on an empty database and produces every state listed below.

```bash
docker compose run --rm backend python manage.py seed_demo --force
```

## Company, branches and logins

Horizon Group Ltd with three branches: **Mogadishu** (MOG), **Hargeisa** (HGA) and **Nairobi** (NBO). Each has a Sales Manager (also its branch manager for time off), a Project Manager, Finance, HR and employees in the Sales, Finance and Project departments; Mogadishu has the most people. Every login uses the password `OmniOS#Demo2026`.

| Username | Role (department) | Branch | Use it to see |
|---|---|---|---|
| `admin` | Super Admin | all | Everything, Settings > Users and Taxes, all three branches; confirms Sales Managers' own quotations |
| `hr` | HR | Mogadishu | Employees (filter by department), Attendance, Time off, Expenses, Payroll, Recruitment |
| `sales_manager` | Sales Manager | Mogadishu | The team's pipeline and quotations, confirming them; time off as branch manager |
| `sales`, `sales2` | Employee (Sales) | Mogadishu | Own opportunities, activities and quotations |
| `finance` | Finance | Mogadishu | Orders to invoice, invoices, payments, reimbursements, paying payslips |
| `finance_clerk` | Employee (Finance) | Mogadishu | Invoices, payments and orders; creates invoices from orders and registers payments ("Register payment" / "Pay in full", confirmed at once); no bank balances |
| `pm` | Project Manager | Mogadishu | Hand-overs, projects, task assignment, timesheet review, project expenses |
| `employee` | Employee (Project) | Mogadishu | My tasks (with dates and estimated hours), timesheets and the self-service menu |
| `hr_hargeisa`, `sm_hargeisa`, `finance_hargeisa`, `pm_hargeisa` | HR, Sales Manager, Finance, PM | Hargeisa | Branch isolation; `sm_hargeisa` confirmed the Hargeisa quotation and `pm_hargeisa` runs its project |
| `sales_hargeisa`, `clerk_hargeisa`, `dev_hargeisa` | Employees (Sales, Finance, Project) | Hargeisa | Department menus in another branch |
| `hr_nairobi`, `sm_nairobi`, `finance_nairobi`, `pm_nairobi` | HR, Sales Manager, Finance, PM | Nairobi | Branch isolation |
| `sales_nairobi`, `clerk_nairobi`, `dev_nairobi` | Employees (Sales, Finance, Project) | Nairobi | Department menus in another branch |

Each of these users also has an employee record (department, salary and working hours), plus one Project developer without a login (`Deeq Abdi`, a six-day week).

## Taxes

| Branch | Taxes |
|---|---|
| Mogadishu | VAT 5% · Service tax 10% · Old levy 2% (inactive: Sales cannot pick it) |
| Hargeisa | Sales tax 5% |
| Nairobi | VAT 16% |

## CRM and Sales

- **Kanban** (Mogadishu): two cards in New, one in Qualified, one in Proposition, three in Approved (Foods ERP, Energy monitoring, Fleet tracking), and one Lost with its reason. Hargeisa and Nairobi have their own cards.
- **Activities** on the cards: calls, emails, meetings and to-dos with a date and time: two later today (whenever the seed runs), others in the coming days at set times, one overdue (School portal) and one done (Foods ERP). **Stars** from 0 to 5 on the cards.
- **Customers** were created by approving those opportunities, plus *Kaah Express*, created from the quotation form together with its draft quotation (the Approved column; those are linked to their opportunity).
- **Quotations in every status**: Draft (Fleet), Waiting approval (Energy sensors), Rejected with a reason, Expired, and Confirmed.
- **Confirmed quotations and their hand-overs**:
  - *Foods ERP*: the PM took the project over, staffed it and made it active, with tasks and timesheets (5 approved, 1 waiting for review, 1 draft).
  - *Customer portal* (Energy): invoiced from its finance order, issued, and fully paid (a reconciled payment into Salaam Bank and the rest into My Bank): **Paid**.
  - *Fleet tracking rollout*: waiting in **Finance > Orders** as To invoice, and in the PM's **Hand-overs** list without a manager, **To plan**.
  - The *Customer portal* project is taken over by `pm` but still **To plan** (no dates). The *ERP* project is planned (30 days ago to 60 days ahead) with its board: To do, In progress, Review, Done and a **Testing** stage the PM added (one card in it, still in Review); its tasks have deadlines with a time, and two have subtasks ("Data migration" 1/3 done, "Requirements workshop" 2/2).
  - *Telecom billing* (Hargeisa), confirmed by the Super Admin.
- **Leads** in New, Contacted and Unqualified (qualify and convert one to try the lead path).

## Finance

- **Bank accounts**: "My Bank" and "Salaam Bank" (USD) in every branch. Opening balances: Mogadishu 12,500 and 4,800, Hargeisa 3,200 and 1,500, Nairobi 2,100 and 900. Mogadishu's accounts receive the demo payments.
- Two invoices from approved timesheets: one **Partial** (a reconciled payment into My Bank and a pending one into Salaam Bank), one **Unpaid** and overdue.
- One invoice from an order (the customer portal), **Paid**.
- Hargeisa: the billing-integration order is invoiced and issued, due in 30 days, **Unpaid** (try "Register payment" as `finance_hargeisa`).

## HR

- **Attendance**: the past two weeks for `employee`, `pm` and the developer, with some late arrivals and early departures.
- **Time off**: an approved unpaid day last month (it reduces last month's payslip), approved annual leave in about three weeks, a pending sick day (`sales`), and a rejected request with a reason (`pm`).
- **Expenses** in every status: submitted on the ERP project (waiting for the PM), reimbursed, approved and waiting for Finance, rejected with a reason, a draft, and a general expense waiting for HR (`sales`).
- **Payroll** (Mogadishu): last month's payslips confirmed and paid, except the developer's, which is confirmed and waiting for Finance; this month's payslips are drafts.

## Recruitment

One open vacancy (Backend Developer) with three candidates at different stages, including a scheduled interview.
