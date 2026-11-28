# Sample data (`seed_demo`)

`python manage.py seed_demo` fills an empty database with fictional data so every screen has something to show. It refuses to run when `DEBUG=False` unless you pass `--force`, does nothing if the `admin` account already exists, and builds the data through the same service functions as the API. History, totals, hand-overs, audit entries and notifications are therefore as real as if people had clicked through the screens. A test (`apps.core.test_seed`) checks that it runs on an empty database and produces every state listed below.

```bash
docker compose run --rm backend python manage.py seed_demo --force
```

## Company, branches and logins

Horizon Group Ltd with three branches: **Mogadishu** (MOG, branch manager `sales_manager`), **Hargeisa** (HGA) and **Nairobi** (NBO). Every login uses the password `OmniOS#Demo2026`.

| Username | Role | Branch | Use it to see |
|---|---|---|---|
| `admin` | Super Admin | all | Everything, Settings > Taxes, all three branches |
| `hr` | HR | Mogadishu | Employees, Attendance, Time off, Expenses, Payroll, Recruitment |
| `sales` | Sales | Mogadishu | The kanban, quotations, orders, customers |
| `sales_manager` | Sales, branch manager | Mogadishu | Confirming quotations; deciding time off |
| `finance` | Finance | Mogadishu | Orders to invoice, invoices, payments, reimbursements, paying payslips |
| `pm` | Project Manager | Mogadishu | Hand-overs, projects, tasks, timesheet review, project expenses |
| `employee` | Employee | Mogadishu | The self-service menu |
| `sales_hargeisa` | Sales | Hargeisa | Branch isolation: none of Mogadishu's data |
| `sales_nairobi` | Sales | Nairobi | Branch isolation |

Each of these users also has an employee profile (with a salary and working hours), plus one developer without a login (`Deeq Abdi`, a six-day week).

## Taxes

| Branch | Taxes |
|---|---|
| Mogadishu | VAT 5% · Service tax 10% · Old levy 2% (inactive: Sales cannot pick it) |
| Hargeisa | Sales tax 5% |
| Nairobi | VAT 16% |

## CRM and Sales

- **Kanban** (Mogadishu): two cards in New, one in Qualified, one in Proposition, three in Approved (Foods ERP, Energy monitoring, Fleet tracking), and one Lost with its reason. Hargeisa and Nairobi have their own cards.
- **Activities** on the cards: calls, emails, meetings and to-dos for the coming days, two due today, one overdue (School portal) and one done (Foods ERP). **Stars** from 0 to 5 on the cards.
- **Customers** were created by approving those opportunities, plus *Kaah Express*, created from the quotation form together with its draft quotation (the Approved column; those are linked to their opportunity).
- **Quotations in every status**: Draft (Fleet), Waiting approval (Energy sensors), Rejected with a reason, Expired, and Confirmed.
- **Confirmed quotations and their hand-overs**:
  - *Foods ERP*: the PM took the project over, staffed it and made it active, with tasks and timesheets (5 approved, 1 waiting for review, 1 draft).
  - *Customer portal* (Energy): invoiced from its finance order, issued, and partly paid with a reconciled payment.
  - *Fleet tracking rollout*: waiting in **Finance > Orders** as To invoice, and in the PM's **Hand-overs** list without a manager.
  - *Telecom billing* (Hargeisa), confirmed by the Super Admin.
- **Leads** in New, Contacted and Unqualified (qualify and convert one to try the lead path).

## Finance

- Two invoices from approved timesheets: one partly paid (one reconciled and one pending payment), one overdue.
- One invoice from an order (the customer portal), partly paid and reconciled.

## HR

- **Attendance**: the past two weeks for `employee`, `pm` and the developer, with some late arrivals and early departures.
- **Time off**: an approved unpaid day last month (it reduces last month's payslip), approved annual leave in about three weeks, a pending sick day (`sales`), and a rejected request with a reason (`pm`).
- **Expenses** in every status: submitted on the ERP project (waiting for the PM), reimbursed, approved and waiting for Finance, rejected with a reason, a draft, and a general expense waiting for HR (`sales`).
- **Payroll** (Mogadishu): last month's payslips confirmed and paid, except the developer's, which is confirmed and waiting for Finance; this month's payslips are drafts.

## Recruitment

One open vacancy (Backend Developer) with three candidates at different stages, including a scheduled interview.
