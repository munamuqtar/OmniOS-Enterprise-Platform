# Database architecture

PostgreSQL schema of the OmniOS Enterprise Platform. This file is **generated from the Django models**
(`python manage.py dbdocs --output ../docs/database.md`), so it always matches the migrations.

## Design principles

- **One source of truth.** Django migrations create the schema. PostgreSQL 14 or newer.
- **Keys and timestamps.** Every table has a UUID primary key plus `created_at` and `updated_at`.
- **Money is exact.** Amounts are stored as decimals, never floats, and every total is calculated on the server.
- **Nothing is silently deleted.** Business records use PROTECT foreign keys, so a client, project or invoice cannot be removed while other records depend on it. Records are closed with a status (cancelled, inactive, terminated) instead.
- **Branch isolation.** Every branch-owned record carries a branch, either directly or through its project or invoice. Every query is filtered by the branches assigned to the user (table `accounts_userbranch`).
- **Workflow history.** Status changes and decisions are kept in dedicated tables (lead, opportunity, application and invoice status history, quotation and timesheet approvals), so every decision can be explained later.
- **Audit trail.** `audit_auditlog` is append-only. It stores the user, module, record, branch, client IP, and the previous and new values as JSON. Passwords are never logged.
- **Integrity in the database, not only in code.** Unique numbers (invoice, payment, quotation, project, employee), composite unique keys (candidate and vacancy, user and role, user and branch, project and employee), a partial unique constraint that stops one payment reference being recorded twice on the same invoice, and indexes on branch and status columns.
- **Concurrency.** Approvals, conversions and payments run inside transactions with row locks (`SELECT ... FOR UPDATE`), so two people cannot approve or convert the same record twice.

_Generated on 2026-11-30. 46 tables._

## Tables by module

| Module | Tables |
|---|---|
| Roles and permissions | `access_control_permission`, `access_control_role` |
| Users and access | `accounts_user`, `accounts_userbranch`, `accounts_userrole` |
| Audit log | `audit_auditlog` |
| Branches | `branches_branch` |
| CRM (leads, clients, opportunities) | `crm_activity`, `crm_client`, `crm_lead`, `crm_leadactivity`, `crm_leadstatushistory`, `crm_opportunity`, `crm_opportunitystagehistory` |
| Finance (finance orders, invoices and payments) | `finance_bankaccount`, `finance_financeorder`, `finance_invoice`, `finance_invoiceitem`, `finance_invoicestatushistory`, `finance_payment` |
| HR (employees, attendance, time off, expenses, payroll) | `hr_attendance`, `hr_department`, `hr_employee`, `hr_expense`, `hr_payslip`, `hr_timeoffrequest` |
| Notifications | `notifications_notification` |
| Organization | `organizations_organization` |
| Projects and tasks | `projects_project`, `projects_projectmember`, `projects_projectstage`, `projects_task`, `projects_taskstagehistory` |
| Recruitment | `recruitment_applicationstagehistory`, `recruitment_candidate`, `recruitment_jobvacancy`, `recruitment_recruitmentapplication`, `recruitment_recruitmentnote` |
| Sales (taxes, quotations, approvals, sales orders) | `sales_quote`, `sales_quoteapproval`, `sales_quoteitem`, `sales_salesorder`, `sales_salesorderline`, `sales_tax` |
| Timesheets | `timesheets_timesheet`, `timesheets_timesheetapproval` |

## Relationships

Each line goes from the referenced (parent) table to the table that holds the foreign key. One parent can have many children. A circle on the parent side means the link is optional.

### Roles and permissions

```mermaid
erDiagram
    PERMISSION {
        uuid id PK
    }
    ROLE {
        uuid id PK
    }
```

### Users and access

```mermaid
erDiagram
    BRANCH {
        uuid id PK
    }
    ROLE {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    USERBRANCH {
        uuid id PK
    }
    USERROLE {
        uuid id PK
    }
    USER ||--o{ USERBRANCH : "user"
    BRANCH ||--o{ USERBRANCH : "branch"
    USER ||--o{ USERROLE : "user"
    ROLE ||--o{ USERROLE : "role"
```

### Audit log

```mermaid
erDiagram
    AUDITLOG {
        uuid id PK
    }
    BRANCH {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    USER |o--o{ AUDITLOG : "user"
    BRANCH |o--o{ AUDITLOG : "branch"
```

### Branches

```mermaid
erDiagram
    BRANCH {
        uuid id PK
    }
    ORGANIZATION {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    ORGANIZATION ||--o{ BRANCH : "organization"
    USER |o--o{ BRANCH : "manager"
```

### CRM (leads, clients, opportunities)

```mermaid
erDiagram
    ACTIVITY {
        uuid id PK
    }
    BRANCH {
        uuid id PK
    }
    CLIENT {
        uuid id PK
    }
    LEAD {
        uuid id PK
    }
    LEADACTIVITY {
        uuid id PK
    }
    LEADSTATUSHISTORY {
        uuid id PK
    }
    OPPORTUNITY {
        uuid id PK
    }
    OPPORTUNITYSTAGEHISTORY {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    OPPORTUNITY ||--o{ ACTIVITY : "opportunity"
    USER |o--o{ ACTIVITY : "created_by"
    USER |o--o{ ACTIVITY : "assigned_to"
    BRANCH ||--o{ CLIENT : "branch"
    USER |o--o{ CLIENT : "created_by"
    BRANCH ||--o{ LEAD : "branch"
    USER |o--o{ LEAD : "owner"
    CLIENT |o--o| LEAD : "converted_client"
    USER |o--o{ LEAD : "created_by"
    LEAD ||--o{ LEADACTIVITY : "lead"
    USER |o--o{ LEADACTIVITY : "created_by"
    LEAD ||--o{ LEADSTATUSHISTORY : "lead"
    USER |o--o{ LEADSTATUSHISTORY : "changed_by"
    LEAD |o--o{ OPPORTUNITY : "lead"
    CLIENT |o--o{ OPPORTUNITY : "client"
    BRANCH ||--o{ OPPORTUNITY : "branch"
    USER |o--o{ OPPORTUNITY : "owner"
    USER |o--o{ OPPORTUNITY : "created_by"
    OPPORTUNITY ||--o{ OPPORTUNITYSTAGEHISTORY : "opportunity"
    USER |o--o{ OPPORTUNITYSTAGEHISTORY : "changed_by"
```

### Finance (finance orders, invoices and payments)

```mermaid
erDiagram
    BANKACCOUNT {
        uuid id PK
    }
    BRANCH {
        uuid id PK
    }
    CLIENT {
        uuid id PK
    }
    FINANCEORDER {
        uuid id PK
    }
    INVOICE {
        uuid id PK
    }
    INVOICEITEM {
        uuid id PK
    }
    INVOICESTATUSHISTORY {
        uuid id PK
    }
    PAYMENT {
        uuid id PK
    }
    PROJECT {
        uuid id PK
    }
    SALESORDER {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    BRANCH ||--o{ BANKACCOUNT : "branch"
    USER |o--o{ BANKACCOUNT : "created_by"
    SALESORDER ||--o| FINANCEORDER : "sales_order"
    CLIENT ||--o{ FINANCEORDER : "client"
    BRANCH ||--o{ FINANCEORDER : "branch"
    PROJECT ||--o{ FINANCEORDER : "project"
    USER |o--o{ FINANCEORDER : "created_by"
    CLIENT ||--o{ INVOICE : "client"
    BRANCH ||--o{ INVOICE : "branch"
    PROJECT ||--o{ INVOICE : "project"
    FINANCEORDER |o--o{ INVOICE : "order"
    USER |o--o{ INVOICE : "created_by"
    INVOICE ||--o{ INVOICEITEM : "invoice"
    INVOICE ||--o{ INVOICESTATUSHISTORY : "invoice"
    USER |o--o{ INVOICESTATUSHISTORY : "changed_by"
    INVOICE ||--o{ PAYMENT : "invoice"
    CLIENT ||--o{ PAYMENT : "client"
    BANKACCOUNT ||--o{ PAYMENT : "bank_account"
    USER |o--o{ PAYMENT : "recorded_by"
    USER |o--o{ PAYMENT : "reconciled_by"
```

### HR (employees, attendance, time off, expenses, payroll)

```mermaid
erDiagram
    ATTENDANCE {
        uuid id PK
    }
    BRANCH {
        uuid id PK
    }
    DEPARTMENT {
        uuid id PK
    }
    EMPLOYEE {
        uuid id PK
    }
    EXPENSE {
        uuid id PK
    }
    ORGANIZATION {
        uuid id PK
    }
    PAYSLIP {
        uuid id PK
    }
    PROJECT {
        uuid id PK
    }
    TIMEOFFREQUEST {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    EMPLOYEE ||--o{ ATTENDANCE : "employee"
    ORGANIZATION ||--o{ DEPARTMENT : "organization"
    USER |o--o| EMPLOYEE : "user"
    DEPARTMENT |o--o{ EMPLOYEE : "department"
    BRANCH ||--o{ EMPLOYEE : "branch"
    EMPLOYEE ||--o{ EXPENSE : "employee"
    PROJECT |o--o{ EXPENSE : "project"
    USER |o--o{ EXPENSE : "decided_by"
    USER |o--o{ EXPENSE : "reimbursed_by"
    EMPLOYEE ||--o{ PAYSLIP : "employee"
    USER |o--o{ PAYSLIP : "created_by"
    USER |o--o{ PAYSLIP : "confirmed_by"
    USER |o--o{ PAYSLIP : "paid_by"
    EMPLOYEE ||--o{ TIMEOFFREQUEST : "employee"
    USER |o--o{ TIMEOFFREQUEST : "decided_by"
```

### Notifications

```mermaid
erDiagram
    BRANCH {
        uuid id PK
    }
    NOTIFICATION {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    USER ||--o{ NOTIFICATION : "recipient"
    BRANCH |o--o{ NOTIFICATION : "branch"
```

### Organization

```mermaid
erDiagram
    ORGANIZATION {
        uuid id PK
    }
```

### Projects and tasks

```mermaid
erDiagram
    BRANCH {
        uuid id PK
    }
    CLIENT {
        uuid id PK
    }
    EMPLOYEE {
        uuid id PK
    }
    PROJECT {
        uuid id PK
    }
    PROJECTMEMBER {
        uuid id PK
    }
    PROJECTSTAGE {
        uuid id PK
    }
    TASK {
        uuid id PK
    }
    TASKSTAGEHISTORY {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    CLIENT ||--o{ PROJECT : "client"
    BRANCH ||--o{ PROJECT : "branch"
    USER |o--o{ PROJECT : "manager"
    USER |o--o{ PROJECT : "created_by"
    PROJECT ||--o{ PROJECTMEMBER : "project"
    EMPLOYEE ||--o{ PROJECTMEMBER : "employee"
    PROJECT ||--o{ PROJECTSTAGE : "project"
    PROJECT ||--o{ TASK : "project"
    EMPLOYEE |o--o{ TASK : "assigned_employee"
    PROJECTSTAGE |o--o{ TASK : "stage"
    TASK |o--o{ TASK : "parent"
    USER |o--o{ TASK : "created_by"
    TASK ||--o{ TASKSTAGEHISTORY : "task"
    USER |o--o{ TASKSTAGEHISTORY : "changed_by"
```

### Recruitment

```mermaid
erDiagram
    APPLICATIONSTAGEHISTORY {
        uuid id PK
    }
    BRANCH {
        uuid id PK
    }
    CANDIDATE {
        uuid id PK
    }
    DEPARTMENT {
        uuid id PK
    }
    JOBVACANCY {
        uuid id PK
    }
    RECRUITMENTAPPLICATION {
        uuid id PK
    }
    RECRUITMENTNOTE {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    RECRUITMENTAPPLICATION ||--o{ APPLICATIONSTAGEHISTORY : "application"
    USER |o--o{ APPLICATIONSTAGEHISTORY : "changed_by"
    BRANCH ||--o{ CANDIDATE : "branch"
    DEPARTMENT |o--o{ JOBVACANCY : "department"
    BRANCH ||--o{ JOBVACANCY : "branch"
    USER |o--o{ JOBVACANCY : "created_by"
    CANDIDATE ||--o{ RECRUITMENTAPPLICATION : "candidate"
    JOBVACANCY ||--o{ RECRUITMENTAPPLICATION : "vacancy"
    BRANCH ||--o{ RECRUITMENTAPPLICATION : "branch"
    RECRUITMENTAPPLICATION ||--o{ RECRUITMENTNOTE : "application"
    USER |o--o{ RECRUITMENTNOTE : "author"
```

### Sales (taxes, quotations, approvals, sales orders)

```mermaid
erDiagram
    BRANCH {
        uuid id PK
    }
    CLIENT {
        uuid id PK
    }
    LEAD {
        uuid id PK
    }
    OPPORTUNITY {
        uuid id PK
    }
    PROJECT {
        uuid id PK
    }
    QUOTE {
        uuid id PK
    }
    QUOTEAPPROVAL {
        uuid id PK
    }
    QUOTEITEM {
        uuid id PK
    }
    SALESORDER {
        uuid id PK
    }
    SALESORDERLINE {
        uuid id PK
    }
    TAX {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    CLIENT |o--o{ QUOTE : "client"
    LEAD |o--o{ QUOTE : "lead"
    OPPORTUNITY |o--o{ QUOTE : "opportunity"
    BRANCH ||--o{ QUOTE : "branch"
    USER |o--o{ QUOTE : "created_by"
    USER |o--o{ QUOTE : "salesperson"
    PROJECT |o--o{ QUOTE : "converted_project"
    QUOTE ||--o{ QUOTEAPPROVAL : "quote"
    USER |o--o{ QUOTEAPPROVAL : "actor"
    QUOTE ||--o{ QUOTEITEM : "quote"
    TAX |o--o{ QUOTEITEM : "tax"
    QUOTE ||--o| SALESORDER : "quote"
    CLIENT ||--o{ SALESORDER : "client"
    BRANCH ||--o{ SALESORDER : "branch"
    PROJECT |o--o| SALESORDER : "project"
    USER |o--o{ SALESORDER : "created_by"
    SALESORDER ||--o{ SALESORDERLINE : "order"
    BRANCH ||--o{ TAX : "branch"
```

### Timesheets

```mermaid
erDiagram
    EMPLOYEE {
        uuid id PK
    }
    INVOICEITEM {
        uuid id PK
    }
    PROJECT {
        uuid id PK
    }
    TASK {
        uuid id PK
    }
    TIMESHEET {
        uuid id PK
    }
    TIMESHEETAPPROVAL {
        uuid id PK
    }
    USER {
        uuid id PK
    }
    EMPLOYEE ||--o{ TIMESHEET : "employee"
    PROJECT ||--o{ TIMESHEET : "project"
    TASK ||--o{ TIMESHEET : "task"
    USER |o--o{ TIMESHEET : "reviewed_by"
    INVOICEITEM |o--o{ TIMESHEET : "invoice_item"
    TIMESHEET ||--o{ TIMESHEETAPPROVAL : "timesheet"
    USER |o--o{ TIMESHEETAPPROVAL : "actor"
```

## Table reference

### Roles and permissions

#### `access_control_permission` (Permission)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `codename` | varchar(100) | no | unique |
| `description` | varchar(255) | no |  |

#### `access_control_role` (Role)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `code` | varchar(30) | no | unique; values: super_admin, hr, sales_manager, finance, project_manager, employee |
| `name` | varchar(100) | no |  |
| `description` | text | no |  |

### Users and access

#### `accounts_user` (User)

| Column | Type | Null | Notes |
|---|---|---|---|
| `password` | varchar(128) | no |  |
| `last_login` | timestamptz | yes |  |
| `is_superuser` | boolean | no | default: False |
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `username` | varchar(150) | no | unique |
| `email` | varchar(254) | no | unique |
| `first_name` | varchar(100) | no |  |
| `last_name` | varchar(100) | no |  |
| `is_active` | boolean | no | default: True |
| `is_staff` | boolean | no | default: False |

#### `accounts_userbranch` (UserBranch)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `user_id` | uuid | no | FK to `accounts_user` (CASCADE) |
| `branch_id` | uuid | no | FK to `branches_branch` (CASCADE) |

- unique together: user, branch

#### `accounts_userrole` (UserRole)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `user_id` | uuid | no | FK to `accounts_user` (CASCADE) |
| `role_id` | uuid | no | FK to `access_control_role` (CASCADE) |

- unique together: user, role

### Audit log

#### `audit_auditlog` (AuditLog)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `user_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `action` | varchar(20) | no |  |
| `module` | varchar(30) | no |  |
| `record_type` | varchar(60) | no |  |
| `record_id` | varchar(64) | no |  |
| `record_repr` | varchar(255) | no |  |
| `branch_id` | uuid | yes | FK to `branches_branch` (SET_NULL) |
| `old_values` | jsonb | yes |  |
| `new_values` | jsonb | yes |  |
| `ip_address` | inet | yes |  |

- index: module, created_at
- index: branch, created_at
- index: record_type, record_id

### Branches

#### `branches_branch` (Branch)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `organization_id` | uuid | no | FK to `organizations_organization` (PROTECT) |
| `name` | varchar(200) | no |  |
| `branch_code` | varchar(30) | no | unique |
| `address` | text | no |  |
| `phone` | varchar(30) | no |  |
| `email` | varchar(254) | no |  |
| `manager_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `status` | varchar(10) | no | default: Branch.Status.ACTIVE; values: active, inactive |

- index: organization, status

### CRM (leads, clients, opportunities)

#### `crm_activity` (Activity)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `opportunity_id` | uuid | no | FK to `crm_opportunity` (CASCADE) |
| `type` | varchar(10) | no | default: Activity.Type.TODO; values: call, email, meeting, todo |
| `summary` | varchar(255) | no |  |
| `due_at` | timestamptz | yes |  |
| `status` | varchar(10) | no | default: Activity.Status.PLANNED; values: planned, done |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `assigned_to_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `done_at` | timestamptz | yes |  |

- index: opportunity, status
- index: assigned_to, status, due_at

#### `crm_client` (Client)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `name` | varchar(200) | no |  |
| `company_name` | varchar(200) | no |  |
| `contact_person` | varchar(200) | no |  |
| `email` | varchar(254) | no |  |
| `phone` | varchar(30) | no |  |
| `address` | text | no |  |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `status` | varchar(10) | no | default: Client.Status.ACTIVE; values: active, inactive |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, status
- index: email

#### `crm_lead` (Lead)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `name` | varchar(200) | no |  |
| `company_name` | varchar(200) | no |  |
| `email` | varchar(254) | no |  |
| `phone` | varchar(30) | no |  |
| `source` | varchar(100) | no |  |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `owner_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `notes` | text | no |  |
| `status` | varchar(12) | no | default: Lead.Status.NEW; values: new, contacted, pending, qualified, unqualified, converted |
| `business_requirement` | text | no |  |
| `budget` | decimal(14,2) | yes |  |
| `customer_interest` | varchar(200) | no |  |
| `expected_timeline` | varchar(200) | no |  |
| `unqualified_reason` | text | no |  |
| `converted_client_id` | uuid | yes | unique; FK to `crm_client` (SET_NULL) |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, status
- index: owner

#### `crm_leadactivity` (LeadActivity)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `lead_id` | uuid | no | FK to `crm_lead` (CASCADE) |
| `kind` | varchar(12) | no | values: call, email, meeting, note, follow_up |
| `description` | text | no |  |
| `activity_date` | timestamptz | no |  |
| `next_follow_up` | timestamptz | yes |  |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

#### `crm_leadstatushistory` (LeadStatusHistory)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `lead_id` | uuid | no | FK to `crm_lead` (CASCADE) |
| `from_status` | varchar(12) | no |  |
| `to_status` | varchar(12) | no |  |
| `changed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reason` | text | no |  |

#### `crm_opportunity` (Opportunity)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `name` | varchar(200) | no |  |
| `contact_name` | varchar(200) | no |  |
| `contact_email` | varchar(254) | no |  |
| `contact_phone` | varchar(30) | no |  |
| `lead_id` | uuid | yes | FK to `crm_lead` (PROTECT) |
| `client_id` | uuid | yes | FK to `crm_client` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `owner_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `expected_revenue` | decimal(14,2) | no |  |
| `probability` | smallint (>= 0) | no | default: 10 |
| `priority` | smallint (>= 0) | no | default: 0 |
| `expected_close_date` | date | yes |  |
| `stage` | varchar(14) | no | default: Opportunity.Stage.NEW; values: new, qualified, proposition, approved, lost |
| `lost_reason` | text | no |  |
| `approved_at` | timestamptz | yes |  |
| `notes` | text | no |  |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, stage

#### `crm_opportunitystagehistory` (OpportunityStageHistory)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `opportunity_id` | uuid | no | FK to `crm_opportunity` (CASCADE) |
| `from_stage` | varchar(14) | no |  |
| `to_stage` | varchar(14) | no |  |
| `changed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reason` | text | no |  |

### Finance (finance orders, invoices and payments)

#### `finance_bankaccount` (BankAccount)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `name` | varchar(100) | no |  |
| `account_number` | varchar(50) | no |  |
| `currency` | varchar(3) | no |  |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `opening_balance` | decimal(14,2) | no | default: Decimal('0') |
| `active` | boolean | no | default: True |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- constraint `uniq_bank_account_name_per_branch`: unique on branch, name

#### `finance_financeorder` (FinanceOrder)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `number` | varchar(30) | no | unique |
| `sales_order_id` | uuid | no | unique; FK to `sales_salesorder` (PROTECT) |
| `client_id` | uuid | no | FK to `crm_client` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `project_id` | uuid | no | FK to `projects_project` (PROTECT) |
| `currency` | varchar(3) | no | default: 'USD' |
| `subtotal` | decimal(14,2) | no | default: Decimal('0') |
| `discount` | decimal(14,2) | no | default: Decimal('0') |
| `tax` | decimal(14,2) | no | default: Decimal('0') |
| `total` | decimal(14,2) | no | default: Decimal('0') |
| `status` | varchar(12) | no | default: FinanceOrder.Status.TO_INVOICE; values: to_invoice, invoiced |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, status

#### `finance_invoice` (Invoice)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `invoice_number` | varchar(30) | no | unique |
| `client_id` | uuid | no | FK to `crm_client` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `project_id` | uuid | no | FK to `projects_project` (PROTECT) |
| `issue_date` | date | no | default: generated |
| `due_date` | date | no |  |
| `currency` | varchar(3) | no | default: 'USD' |
| `subtotal` | decimal(14,2) | no | default: Decimal('0') |
| `discount` | decimal(14,2) | no | default: Decimal('0') |
| `tax_rate` | decimal(5,2) | no | default: Decimal('0') |
| `tax` | decimal(14,2) | no | default: Decimal('0') |
| `total` | decimal(14,2) | no | default: Decimal('0') |
| `amount_paid` | decimal(14,2) | no | default: Decimal('0') |
| `balance` | decimal(14,2) | no | default: Decimal('0') |
| `status` | varchar(14) | no | default: Invoice.Status.DRAFT; values: draft, issued, partially_paid, paid, overdue, cancelled |
| `cancel_reason` | text | no |  |
| `notes` | text | no |  |
| `invoice_source` | varchar(12) | no | default: Invoice.Source.TIMESHEETS; values: timesheets, order |
| `order_id` | uuid | yes | FK to `finance_financeorder` (PROTECT) |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, status
- index: due_date

#### `finance_invoiceitem` (InvoiceItem)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `invoice_id` | uuid | no | FK to `finance_invoice` (CASCADE) |
| `description` | varchar(255) | no |  |
| `quantity` | decimal(10,2) | no |  |
| `unit_price` | decimal(14,2) | no |  |
| `unit` | varchar(10) | no |  |
| `tax_name` | varchar(100) | no |  |
| `tax_rate` | decimal(5,2) | yes |  |
| `tax_amount` | decimal(14,2) | no | default: Decimal('0') |
| `line_total` | decimal(14,2) | no | default: Decimal('0') |

#### `finance_invoicestatushistory` (InvoiceStatusHistory)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `invoice_id` | uuid | no | FK to `finance_invoice` (CASCADE) |
| `from_status` | varchar(14) | no |  |
| `to_status` | varchar(14) | no |  |
| `changed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reason` | text | no |  |

#### `finance_payment` (Payment)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `payment_number` | varchar(30) | no | unique |
| `invoice_id` | uuid | no | FK to `finance_invoice` (PROTECT) |
| `client_id` | uuid | no | FK to `crm_client` (PROTECT) |
| `bank_account_id` | uuid | no | FK to `finance_bankaccount` (PROTECT) |
| `amount` | decimal(14,2) | no |  |
| `method` | varchar(14) | no | values: bank_transfer, cash, mobile_money, card, cheque |
| `reference` | varchar(100) | no |  |
| `payment_date` | date | no |  |
| `status` | varchar(12) | no | default: Payment.Status.CONFIRMED; values: pending, confirmed, reconciled, rejected |
| `notes` | text | no |  |
| `reject_reason` | text | no |  |
| `recorded_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reconciled_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reconciled_at` | timestamptz | yes |  |
| `idempotency_key` | varchar(64) | yes | unique |

- constraint `uniq_active_payment_reference`: unique on invoice, reference (partial, ignores rejected rows)
- index: invoice, status

### HR (employees, attendance, time off, expenses, payroll)

#### `hr_attendance` (Attendance)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `employee_id` | uuid | no | FK to `hr_employee` (PROTECT) |
| `date` | date | no |  |
| `check_in` | timestamptz | no |  |
| `check_out` | timestamptz | yes |  |
| `worked_hours` | decimal(5,2) | no | default: 0 |
| `is_late` | boolean | no | default: False |
| `left_early` | boolean | no | default: False |
| `on_leave` | boolean | no | default: False |

- constraint `one_open_attendance_per_employee`: unique on employee (partial, ignores rejected rows)
- index: employee, date

#### `hr_department` (Department)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `organization_id` | uuid | no | FK to `organizations_organization` (PROTECT) |
| `name` | varchar(150) | no |  |
| `code` | varchar(30) | no |  |
| `description` | text | no |  |

- unique together: organization, code

#### `hr_employee` (Employee)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `user_id` | uuid | yes | unique; FK to `accounts_user` (SET_NULL) |
| `employee_number` | varchar(30) | no | unique |
| `first_name` | varchar(100) | no |  |
| `last_name` | varchar(100) | no |  |
| `email` | varchar(254) | no | unique |
| `phone` | varchar(30) | no |  |
| `address` | text | no |  |
| `department_id` | uuid | yes | FK to `hr_department` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `position` | varchar(150) | no |  |
| `work_department` | varchar(10) | no | default: Employee.WorkDepartment.OTHER; values: sales, finance, project, hr, other |
| `hire_date` | date | no |  |
| `status` | varchar(12) | no | default: Employee.Status.ACTIVE; values: active, on_leave, suspended, terminated |
| `salary` | decimal(12,2) | no | default: 0 |
| `salary_currency` | varchar(3) | no | default: 'USD' |
| `work_start` | timefield | no | default: datetime.time(8, 0) |
| `work_end` | timefield | no | default: datetime.time(16, 0) |
| `hours_per_day` | decimal(4,2) | no | default: 8 |
| `working_days` | jsonb | no | default: generated |

- index: branch, status
- index: branch, work_department

#### `hr_expense` (Expense)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `employee_id` | uuid | no | FK to `hr_employee` (PROTECT) |
| `date` | date | no |  |
| `category` | varchar(14) | no | values: travel, transport, meals, accommodation, supplies, other |
| `amount` | decimal(12,2) | no |  |
| `currency` | varchar(3) | no | default: 'USD' |
| `description` | varchar(255) | no |  |
| `receipt` | varchar (file path) | yes |  |
| `project_id` | uuid | yes | FK to `projects_project` (PROTECT) |
| `status` | varchar(10) | no | default: Expense.Status.DRAFT; values: draft, submitted, approved, rejected, reimbursed |
| `submitted_at` | timestamptz | yes |  |
| `decided_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `decided_at` | timestamptz | yes |  |
| `reject_reason` | text | no |  |
| `reimbursed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reimbursed_at` | timestamptz | yes |  |
| `reimbursement_reference` | varchar(60) | no |  |

- index: employee, status
- index: project, status

#### `hr_payslip` (Payslip)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `employee_id` | uuid | no | FK to `hr_employee` (PROTECT) |
| `period` | date | no |  |
| `currency` | varchar(3) | no | default: 'USD' |
| `base_salary` | decimal(12,2) | no |  |
| `allowances` | decimal(12,2) | no | default: 0 |
| `deductions` | decimal(12,2) | no | default: 0 |
| `working_days` | smallint (>= 0) | no | default: 0 |
| `unpaid_leave_days` | decimal(5,1) | no | default: 0 |
| `unpaid_leave_deduction` | decimal(12,2) | no | default: 0 |
| `net_pay` | decimal(12,2) | no | default: 0 |
| `status` | varchar(10) | no | default: Payslip.Status.DRAFT; values: draft, confirmed, paid |
| `notes` | text | no |  |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `confirmed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `confirmed_at` | timestamptz | yes |  |
| `paid_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `paid_at` | timestamptz | yes |  |
| `payment_reference` | varchar(60) | no |  |

- constraint `one_payslip_per_employee_per_month`: unique on employee, period
- index: period, status

#### `hr_timeoffrequest` (TimeOffRequest)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `employee_id` | uuid | no | FK to `hr_employee` (PROTECT) |
| `type` | varchar(10) | no | values: annual, sick, unpaid, other |
| `start_date` | date | no |  |
| `end_date` | date | no |  |
| `days` | decimal(5,1) | no | default: 0 |
| `reason` | text | no |  |
| `status` | varchar(10) | no | default: TimeOffRequest.Status.PENDING; values: pending, approved, rejected, cancelled |
| `decided_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `decided_at` | timestamptz | yes |  |
| `decision_reason` | text | no |  |

- index: employee, status
- index: start_date, end_date

### Notifications

#### `notifications_notification` (Notification)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `recipient_id` | uuid | no | FK to `accounts_user` (CASCADE) |
| `kind` | varchar(24) | no | values: lead_assigned, quote_submitted, quote_approved, quote_rejected, project_assigned, task_assigned, timesheet_submitted, timesheet_approved, timesheet_rejected, invoice_issued, payment_recorded, project_handover, order_to_invoice, time_off_requested, time_off_decided, expense_submitted, expense_decided, expense_reimbursed, payslip_confirmed, payslip_paid |
| `title` | varchar(200) | no |  |
| `message` | text | no |  |
| `branch_id` | uuid | yes | FK to `branches_branch` (SET_NULL) |
| `related_type` | varchar(60) | no |  |
| `related_id` | uuid | yes |  |
| `is_read` | boolean | no | default: False |
| `read_at` | timestamptz | yes |  |

- index: recipient, is_read

### Organization

#### `organizations_organization` (Organization)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `name` | varchar(200) | no |  |
| `company_code` | varchar(30) | no | unique |
| `email` | varchar(254) | no |  |
| `phone` | varchar(30) | no |  |
| `address` | text | no |  |
| `logo` | varchar (file path) | yes |  |
| `status` | varchar(10) | no | default: Organization.Status.ACTIVE; values: active, inactive |

### Projects and tasks

#### `projects_project` (Project)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `project_code` | varchar(30) | no | unique |
| `name` | varchar(200) | no |  |
| `client_id` | uuid | no | FK to `crm_client` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `description` | text | no |  |
| `start_date` | date | yes |  |
| `end_date` | date | yes |  |
| `planning_notes` | text | no | default: '' |
| `budget` | decimal(14,2) | yes |  |
| `manager_id` | uuid | yes | FK to `accounts_user` (PROTECT) |
| `status` | varchar(12) | no | default: Project.Status.DRAFT; values: to_plan, draft, planned, active, on_hold, completed, cancelled |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, status

#### `projects_projectmember` (ProjectMember)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `project_id` | uuid | no | FK to `projects_project` (CASCADE) |
| `employee_id` | uuid | no | FK to `hr_employee` (PROTECT) |
| `role` | varchar(100) | no |  |

- unique together: project, employee

#### `projects_projectstage` (ProjectStage)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `project_id` | uuid | no | FK to `projects_project` (CASCADE) |
| `name` | varchar(60) | no |  |
| `sequence` | integer (>= 0) | no | default: 0 |
| `folded` | boolean | no | default: False |
| `status` | varchar(12) | no | default: '' |

- constraint `uniq_stage_name_per_project`: unique on project, name

#### `projects_task` (Task)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `project_id` | uuid | no | FK to `projects_project` (PROTECT) |
| `title` | varchar(200) | no |  |
| `description` | text | no |  |
| `assigned_employee_id` | uuid | yes | FK to `hr_employee` (SET_NULL) |
| `start_date` | date | yes |  |
| `due_date` | date | no |  |
| `deadline` | timestamptz | yes |  |
| `estimated_hours` | decimal(6,2) | yes |  |
| `priority` | varchar(10) | no | default: Task.Priority.MEDIUM; values: low, medium, high, urgent |
| `status` | varchar(12) | no | default: Task.Status.TODO; values: todo, in_progress, review, completed |
| `stage_id` | uuid | yes | FK to `projects_projectstage` (PROTECT) |
| `parent_id` | uuid | yes | FK to `projects_task` (CASCADE) |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: project, status
- index: due_date

#### `projects_taskstagehistory` (TaskStageHistory)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `task_id` | uuid | no | FK to `projects_task` (CASCADE) |
| `from_stage` | varchar(60) | no |  |
| `to_stage` | varchar(60) | no |  |
| `from_status` | varchar(12) | no |  |
| `to_status` | varchar(12) | no |  |
| `changed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

### Recruitment

#### `recruitment_applicationstagehistory` (ApplicationStageHistory)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `application_id` | uuid | no | FK to `recruitment_recruitmentapplication` (CASCADE) |
| `from_stage` | varchar(12) | no |  |
| `to_stage` | varchar(12) | no |  |
| `changed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reason` | text | no |  |

#### `recruitment_candidate` (Candidate)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `first_name` | varchar(100) | no |  |
| `last_name` | varchar(100) | no |  |
| `email` | varchar(254) | no |  |
| `phone` | varchar(30) | no |  |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `source` | varchar(100) | no |  |
| `summary` | text | no |  |
| `resume` | varchar (file path) | yes |  |

- unique together: email, branch

#### `recruitment_jobvacancy` (JobVacancy)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `title` | varchar(200) | no |  |
| `department_id` | uuid | yes | FK to `hr_department` (SET_NULL) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `description` | text | no |  |
| `openings` | integer (>= 0) | no | default: 1 |
| `status` | varchar(10) | no | default: JobVacancy.Status.DRAFT; values: draft, open, closed |
| `closing_date` | date | yes |  |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

#### `recruitment_recruitmentapplication` (RecruitmentApplication)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `candidate_id` | uuid | no | FK to `recruitment_candidate` (CASCADE) |
| `vacancy_id` | uuid | no | FK to `recruitment_jobvacancy` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `stage` | varchar(12) | no | default: RecruitmentApplication.Stage.APPLIED; values: applied, screening, interview, evaluation, offered, hired, rejected |
| `rejection_reason` | text | no |  |
| `interview_at` | timestamptz | yes |  |
| `interview_location` | varchar(200) | no |  |

- unique together: candidate, vacancy
- index: branch, stage

#### `recruitment_recruitmentnote` (RecruitmentNote)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `application_id` | uuid | no | FK to `recruitment_recruitmentapplication` (CASCADE) |
| `author_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `note` | text | no |  |

### Sales (taxes, quotations, approvals, sales orders)

#### `sales_quote` (Quote)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `quote_number` | varchar(30) | no | unique |
| `client_id` | uuid | yes | FK to `crm_client` (PROTECT) |
| `lead_id` | uuid | yes | FK to `crm_lead` (PROTECT) |
| `opportunity_id` | uuid | yes | FK to `crm_opportunity` (SET_NULL) |
| `customer_name` | varchar(200) | no |  |
| `customer_email` | varchar(254) | no |  |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `currency` | varchar(3) | no | default: 'USD' |
| `subtotal` | decimal(14,2) | no | default: Decimal('0') |
| `discount` | decimal(14,2) | no | default: Decimal('0') |
| `tax_rate` | decimal(5,2) | no | default: Decimal('0') |
| `tax` | decimal(14,2) | no | default: Decimal('0') |
| `total` | decimal(14,2) | no | default: Decimal('0') |
| `status` | varchar(20) | no | default: Quote.Status.DRAFT; values: draft, submitted, pending_approval, approved, rejected, expired |
| `valid_until` | date | no |  |
| `payment_terms` | varchar(200) | no |  |
| `notes` | text | no |  |
| `revision` | integer (>= 0) | no | default: 1 |
| `confirmed_at` | timestamptz | yes |  |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `salesperson_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `converted_project_id` | uuid | yes | FK to `projects_project` (SET_NULL) |

- index: branch, status

#### `sales_quoteapproval` (QuoteApproval)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `quote_id` | uuid | no | FK to `sales_quote` (CASCADE) |
| `revision` | integer (>= 0) | no |  |
| `decision` | varchar(10) | no | values: submitted, approved, rejected |
| `actor_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reason` | text | no |  |

#### `sales_quoteitem` (QuoteItem)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `quote_id` | uuid | no | FK to `sales_quote` (CASCADE) |
| `description` | varchar(255) | no |  |
| `quantity` | decimal(10,2) | no |  |
| `unit` | varchar(10) | no | default: Unit.PIECES; values: hours, days, pieces, months |
| `unit_price` | decimal(14,2) | no |  |
| `tax_id` | uuid | yes | FK to `sales_tax` (SET_NULL) |
| `tax_name` | varchar(100) | no |  |
| `tax_rate` | decimal(5,2) | yes |  |
| `tax_amount` | decimal(14,2) | no | default: Decimal('0') |
| `line_total` | decimal(14,2) | no | default: Decimal('0') |

#### `sales_salesorder` (SalesOrder)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `order_number` | varchar(30) | no | unique |
| `quote_id` | uuid | no | unique; FK to `sales_quote` (PROTECT) |
| `client_id` | uuid | no | FK to `crm_client` (PROTECT) |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `order_date` | date | no | default: generated |
| `currency` | varchar(3) | no | default: 'USD' |
| `subtotal` | decimal(14,2) | no | default: Decimal('0') |
| `discount` | decimal(14,2) | no | default: Decimal('0') |
| `tax` | decimal(14,2) | no | default: Decimal('0') |
| `total` | decimal(14,2) | no | default: Decimal('0') |
| `status` | varchar(10) | no | default: SalesOrder.Status.CONFIRMED; values: confirmed, invoiced |
| `project_id` | uuid | yes | unique; FK to `projects_project` (SET_NULL) |
| `created_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |

- index: branch, status

#### `sales_salesorderline` (SalesOrderLine)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `order_id` | uuid | no | FK to `sales_salesorder` (CASCADE) |
| `description` | varchar(255) | no |  |
| `quantity` | decimal(10,2) | no |  |
| `unit` | varchar(10) | no | default: Unit.PIECES; values: hours, days, pieces, months |
| `unit_price` | decimal(14,2) | no |  |
| `tax_name` | varchar(100) | no |  |
| `tax_rate` | decimal(5,2) | no | default: Decimal('0') |
| `tax_amount` | decimal(14,2) | no | default: Decimal('0') |
| `line_total` | decimal(14,2) | no | default: Decimal('0') |

#### `sales_tax` (Tax)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `name` | varchar(100) | no |  |
| `rate` | decimal(5,2) | no |  |
| `branch_id` | uuid | no | FK to `branches_branch` (PROTECT) |
| `active` | boolean | no | default: True |

- constraint `uniq_tax_name_per_branch`: unique on branch, name

### Timesheets

#### `timesheets_timesheet` (Timesheet)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `employee_id` | uuid | no | FK to `hr_employee` (PROTECT) |
| `project_id` | uuid | no | FK to `projects_project` (PROTECT) |
| `task_id` | uuid | no | FK to `projects_task` (PROTECT) |
| `work_date` | date | no |  |
| `hours` | decimal(4,2) | no |  |
| `description` | text | no |  |
| `status` | varchar(10) | no | default: Timesheet.Status.DRAFT; values: draft, submitted, approved, rejected |
| `rejection_reason` | text | no |  |
| `reviewed_by_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reviewed_at` | timestamptz | yes |  |
| `invoice_item_id` | uuid | yes | FK to `finance_invoiceitem` (SET_NULL) |

- index: employee, work_date
- index: project, status

#### `timesheets_timesheetapproval` (TimesheetApproval)

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK; default: generated |
| `created_at` | timestamptz | no |  |
| `updated_at` | timestamptz | no |  |
| `timesheet_id` | uuid | no | FK to `timesheets_timesheet` (CASCADE) |
| `decision` | varchar(10) | no | values: submitted, approved, rejected |
| `actor_id` | uuid | yes | FK to `accounts_user` (SET_NULL) |
| `reason` | text | no |  |

