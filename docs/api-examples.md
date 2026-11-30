# API examples

Every endpoint is under `/api/v1/` and answers with the envelope `{"success", "message", "data", "errors"}`. Validation errors are `400` with field errors in `errors`; `401` means not signed in, `403` not allowed, `404` not found or outside your branches. The full schema is in [openapi.yml](openapi.yml) and in Swagger at `/api/v1/docs/`.

The examples use the demo accounts from `seed_demo` (password `OmniOS#Demo2026`) and a stack at `https://localhost` (`-k` accepts the local self-signed certificate).

```bash
API=https://localhost/api/v1
login() { curl -sk "$API/auth/login/" -H 'Content-Type: application/json' \
            -d "{\"username\":\"$1\",\"password\":\"OmniOS#Demo2026\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["access"])'; }
SALES=$(login sales); MANAGER=$(login sales_manager); FIN=$(login finance); PM=$(login pm); HR=$(login hr)
sleep 60; ADMIN=$(login admin)     # the login limit is 5 attempts per minute per visitor
H() { echo "Authorization: Bearer $1"; }
```


## CRM kanban

```bash
# The board: one column per stage with its count, expected revenue and cards
curl -sk "$API/opportunities/board/" -H "$(H $SALES)"

# New opportunity (branch defaults to yours, owner defaults to you)
curl -sk "$API/opportunities/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{
  "name": "Fleet tracking", "contact_name": "Ayaan Warsame", "contact_email": "ayaan@fleet.test",
  "contact_phone": "+252 61 444 0000", "expected_revenue": "3000"}'

# Move it (what a drag does). Approved creates the customer.
curl -sk "$API/opportunities/$OPP/stage/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{"stage":"qualified"}'
curl -sk "$API/opportunities/$OPP/stage/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{"stage":"lost","reason":"Budget"}'
curl -sk "$API/opportunities/$OPP/history/" -H "$(H $SALES)"

# Activities on an opportunity, and the star rating
curl -sk "$API/activities/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{
  "opportunity": "'$OPP'", "type": "call", "summary": "Call about the proposal", "due_at": "2026-12-02T14:30:00+03:00"}'
curl -sk "$API/opportunities/?activity_due=today&activity_mine=true" -H "$(H $SALES)"   # also activity_due=overdue
curl -sk -X POST "$API/activities/$ACTIVITY/done/" -H "$(H $SALES)"
curl -sk -X DELETE "$API/activities/$ACTIVITY/" -H "$(H $SALES)"           # planned ones only
curl -sk "$API/activities/?mine=true&status=planned" -H "$(H $SALES)"
curl -sk -X PATCH "$API/opportunities/$OPP/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{"priority": 4}'
curl -sk "$API/opportunities/board/?min_priority=3&sort=stars" -H "$(H $SALES)"
```

A refused move answers, for example:

```json
{"success": false, "message": "Validation failed", "data": null,
 "errors": {"stage": ["Stages cannot be skipped. Move it to Qualified first."]}}
```

## Taxes, quotations and the hand-over

```bash
# Super Admin: create a tax for a branch.  Sales: list the active taxes of its own branch.
curl -sk "$API/taxes/" -H "$(H $ADMIN)" -H 'Content-Type: application/json' -d '{"name":"VAT","rate":"5","branch":"'$BRANCH'"}'
curl -sk "$API/taxes/" -H "$(H $SALES)"

# Quotation with two lines; one taxed. Totals come back from the server.
curl -sk "$API/quotes/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{
  "client": "'$CUSTOMER'", "opportunity": "'$OPP'", "branch": "'$BRANCH'", "valid_until": "2027-01-31",
  "items": [
    {"description": "Tracker setup", "quantity": "10", "unit": "hours",  "unit_price": "100", "tax": "'$VAT'"},
    {"description": "Platform",      "quantity": "2",  "unit": "months", "unit_price": "250"}]}'
#  -> "subtotal": "1500.00", "tax": "50.00", "total": "1550.00", "customer_email": "ayaan@fleet.test"

# Or create the customer in the same request (created in the quotation's transaction)
curl -sk "$API/quotes/" -H "$(H $SALES)" -H 'Content-Type: application/json' -d '{
  "new_customer": {"name": "Kaah Express", "email": "ops@kaah.test", "phone": "+252 61 555 0311"},
  "branch": "'$BRANCH'", "valid_until": "2027-01-31",
  "items": [{"description": "Courier tracking app", "quantity": "1", "unit": "pieces", "unit_price": "2400"}]}'
#  A duplicate in the branch answers 400 with errors.new_customer.email (or .name) and errors.existing_customer {id, name, email}

curl -sk "$API/quotes/?salesperson=$SALES_USER_ID" -H "$(H $MANAGER)"   # the Sales Manager filters the team's quotations
curl -sk -X POST "$API/quotes/$QUOTE/submit/"  -H "$(H $SALES)"      # Waiting approval
curl -sk -X POST "$API/quotes/$QUOTE/approve/" -H "$(H $MANAGER)"    # Confirmed: order, project, finance order

curl -sk "$API/sales-orders/" -H "$(H $SALES)"                       # read-only for Sales
curl -sk "$API/projects/handovers/?unassigned=1" -H "$(H $PM)"
curl -sk -X POST "$API/projects/$PROJECT/take-over/" -H "$(H $PM)"
```

## Finance: invoice from the order, payment, reconciliation

```bash
curl -sk "$API/finance-orders/?status=to_invoice" -H "$(H $FIN)"
curl -sk "$API/finance-orders/$FO/create-invoice/" -H "$(H $FIN)" -H 'Content-Type: application/json' -d '{"due_date":"2027-01-31"}'
curl -sk -X POST "$API/invoices/$INVOICE/issue/" -H "$(H $FIN)"
BANK=$(curl -sk "$API/bank-accounts/selector/?currency=USD" -H "$(H $FIN)" | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"][0]["id"])')
curl -sk "$API/payments/" -H "$(H $FIN)" -H 'Content-Type: application/json' -d '{
  "invoice": "'$INVOICE'", "amount": "1550", "method": "bank_transfer", "reference": "BT-77", "payment_date": "2026-11-28",
  "bank_account": "'$BANK'"}'
curl -sk -X POST "$API/payments/$PAYMENT/reconcile/" -H "$(H $FIN)"
curl -sk "$API/invoices/?payment_status=paid" -H "$(H $FIN)"                 # unpaid | partial | paid
curl -sk "$API/invoices/$INVOICE/register-payment/" -H "$(H $FIN)" -H 'Content-Type: application/json' -d '{
  "amount": "500.00", "method": "cash", "bank_account": "'$BANK'", "idempotency_key": "one-key-per-dialog"}'
# -> {"invoice": {..."payment_status": "partial"...}, "payment": {..."status": "confirmed"...}, "message": "Partial: 1050.00 USD remaining"}
curl -sk "$API/bank-accounts/" -H "$(H $FIN)"                                  # balances: Finance role and Super Admin only
curl -sk "$API/bank-accounts/$BANK/transactions/" -H "$(H $FIN)"
# Only a Super Admin creates or changes bank accounts (Finance gets 403):
curl -sk "$API/bank-accounts/" -H "$(H $ADMIN)" -H 'Content-Type: application/json' -d '{
  "name": "Dahabshiil", "currency": "USD", "branch": "<branch id>", "opening_balance": "0"}'
```

The timesheet path still works: `GET /invoices/billable/?project=…` then `POST /invoices/` with `timesheet_ids` and `hourly_rate`.

## Users and roles

```bash
# Super Admin: any of the six roles. An Employee needs a department and one branch.
curl -sk "$API/users/" -H "$(H $ADMIN)" -H 'Content-Type: application/json' -d '{
  "username": "sm_new", "email": "sm.new@horizon.test", "password": "Sm!Initial2026x",
  "role_codes": ["sales_manager"], "branch_ids": ["'$BRANCH'"]}'
curl -sk "$API/users/" -H "$(H $ADMIN)" -H 'Content-Type: application/json' -d '{
  "username": "sagal", "email": "sagal@horizon.test", "password": "Sagal!Initial2026",
  "role_codes": ["employee"], "work_department": "sales", "branch_ids": ["'$BRANCH'"]}'
# HR asking for another role answers 403 with a field error:
#   {"success": false, "message": "You are not allowed to do this.", "errors": {"role_codes": ["HR can only create users with the Employee role."]}}
curl -sk "$API/auth/me/" -H "$(H $SALES)"      # "roles": ["employee"], "work_department": "sales", "access": ["employee", "sales"]
curl -sk "$API/employees/?work_department=project&status=active" -H "$(H $HR)"
```

## HR: employee with a login

```bash
curl -sk "$API/employees/" -H "$(H $HR)" -H 'Content-Type: application/json' -d '{
  "full_name": "Hawa Ali", "email": "hawa@horizon.test", "phone": "+252 61 7", "branch": "'$BRANCH'",
  "hire_date": "2026-01-05", "position": "Analyst", "salary": "1800", "work_department": "finance",
  "work_start": "08:00", "work_end": "16:00", "hours_per_day": "8", "working_days": [0,1,2,3,4],
  "username": "hawa", "password": "Hawa!Initial2026"}'
# A duplicate username, an email already used by a login, or a weak password answers 400 with
#   {"errors": {"username": [...], "email": [...], "password": [...]}}

curl -sk "$API/employees/$EMP/reset-password/" -H "$(H $HR)" -H 'Content-Type: application/json' -d '{"password":"N3w!Passw0rd"}'
curl -sk "$API/employees/$EMP/account/" -H "$(H $HR)" -H 'Content-Type: application/json' -d '{"is_active":false}'
```

## Employee self-service

```bash
EMP_TOKEN=$(login employee)
curl -sk -X POST "$API/attendance/check-in/"  -H "$(H $EMP_TOKEN)"
curl -sk -X POST "$API/attendance/check-out/" -H "$(H $EMP_TOKEN)"     # worked_hours, is_late, left_early
curl -sk "$API/time-off/" -H "$(H $EMP_TOKEN)" -H 'Content-Type: application/json' -d '{
  "type": "annual", "start_date": "2026-12-14", "end_date": "2026-12-15", "reason": "Family visit"}'
curl -sk "$API/time-off/balance/" -H "$(H $EMP_TOKEN)"
curl -sk "$API/expenses/" -H "$(H $EMP_TOKEN)" -F date=2026-11-27 -F category=transport -F amount=12.50 \
     -F currency=USD -F description="Bus to site" -F receipt=@bus.pdf
curl -sk -X POST "$API/expenses/$EXPENSE/submit/" -H "$(H $EMP_TOKEN)"
curl -sk "$API/payslips/" -H "$(H $EMP_TOKEN)"                         # confirmed and paid ones only
curl -sk "$API/dashboard/me/" -H "$(H $EMP_TOKEN)"
```

## HR and Finance processing

```bash
curl -sk -X POST "$API/time-off/$REQ/approve/" -H "$(H $HR)"
curl -sk "$API/time-off/$REQ/reject/" -H "$(H $HR)" -H 'Content-Type: application/json' -d '{"reason":"Release week"}'
curl -sk "$API/attendance/?employee=$EMP&date_from=2026-11-01&date_to=2026-11-30" -H "$(H $HR)"
curl -sk "$API/attendance/summary/?month=2026-11" -H "$(H $HR)"

curl -sk -X POST "$API/expenses/$EXPENSE/approve/"   -H "$(H $HR)"     # the project's PM approves project expenses
curl -sk -X POST "$API/expenses/$EXPENSE/reimburse/" -H "$(H $FIN)"
curl -sk "$API/expenses/$EXPENSE/receipt/" -H "$(H $HR)" -o receipt.pdf

curl -sk "$API/payslips/generate/" -H "$(H $HR)" -H 'Content-Type: application/json' -d '{"period":"2026-11"}'
curl -sk -X PUT "$API/payslips/$SLIP/" -H "$(H $HR)" -H 'Content-Type: application/json' -d '{"allowances":"100","deductions":"20"}'
curl -sk -X POST "$API/payslips/$SLIP/confirm/" -H "$(H $HR)"
curl -sk -X POST "$API/payslips/$SLIP/pay/"     -H "$(H $FIN)"         # simulated; reference SIM-PAY-…
```

## Projects: plan, board, tasks and subtasks

```bash
curl -sk "$API/projects/handovers/?needs_planning=1" -H "$(H $PM)"
curl -sk -X POST "$API/projects/$PROJECT/plan/" -H "$(H $PM)" -H 'Content-Type: application/json' -d '{
  "start_date": "2026-12-01", "end_date": "2027-03-31", "notes": "Kick-off on Monday"}'
curl -sk "$API/projects/$PROJECT/board/" -H "$(H $PM)"                           # stages with their cards
curl -sk "$API/project-stages/" -H "$(H $PM)" -H 'Content-Type: application/json' -d '{"project": "'$PROJECT'", "name": "Testing"}'
curl -sk "$API/tasks/" -H "$(H $PM)" -H 'Content-Type: application/json' -d '{
  "project": "'$PROJECT'", "title": "Build API", "start_date": "2026-12-01", "deadline": "2026-12-20T14:30:00+03:00",
  "estimated_hours": "20", "assigned_employee": "'$EMPLOYEE'"}'
curl -sk "$API/tasks/" -H "$(H $PM)" -H 'Content-Type: application/json' -d '{
  "parent": "'$TASK'", "title": "Endpoints", "deadline": "2026-12-15T10:00:00+03:00", "estimated_hours": "6"}'
curl -sk -X POST "$API/tasks/$TASK/move/" -H "$(H $PM)" -H 'Content-Type: application/json' -d '{"stage": "'$STAGE'"}'
curl -sk -X POST "$API/tasks/$SUBTASK/done/" -H "$(H $EMP)" -H 'Content-Type: application/json' -d '{"done": true}'
curl -sk "$API/projects/$PROJECT/time-budget/" -H "$(H $PM)"
```
