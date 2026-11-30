import datetime
from decimal import Decimal
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from apps.access_control.models import Role
from apps.accounts.models import User, UserRole, UserBranch
from apps.branches.models import Branch
from apps.crm import services as crm
from apps.crm.models import Activity, Lead, Opportunity
from apps.finance import services as fin
from apps.finance.models import BankAccount, FinanceOrder
from apps.core.money import money
from apps.hr import services as hrs
from apps.hr.models import Attendance, Department, Employee, Expense
from apps.organizations.models import Organization
from apps.projects import services as proj
from apps.projects.models import Project, Task
from apps.recruitment import services as rec
from apps.recruitment.models import Candidate, JobVacancy, RecruitmentApplication
from apps.sales import services as sales
from apps.sales.models import Quote, Tax
from apps.timesheets import services as tsv
from apps.timesheets.models import Timesheet

TODAY = datetime.date.today()
D = Decimal


def d(n):
    return TODAY + datetime.timedelta(days=n)


class Command(BaseCommand):
    help = "Create fictional demo data and one login per role (development and demo servers only)"

    def add_arguments(self, parser):
        parser.add_argument("--password", default="OmniOS#Demo2026")
        parser.add_argument("--force", action="store_true", help="allow running when DEBUG is False")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("Refusing to create demo accounts while DEBUG is False. Use --force on a demo server only.")
        if User.objects.filter(username="admin").exists():
            self.stdout.write("Demo data already exists. Use a fresh database to seed again.")
            return
        call_command("seed_roles")
        with transaction.atomic():
            users = self.seed(opts["password"])
        self.stdout.write(self.style.SUCCESS("Demo data created."))
        self.stdout.write(f"\nPassword for every account: {opts['password']}\n")
        for u in users:
            roles = ", ".join(sorted(u.role_codes))
            branches = ", ".join(b.name for b in u.branches.all()) or "all"
            self.stdout.write(f"  {u.username:<16} {roles:<28} {branches}")

    # ------------------------------------------------------------------ helpers

    def mk(self, username, role, branches, first, last):
        u = User.objects.create_user(username=username, email=f"{username}@omnios.test", password=self.pw,
                                     first_name=first, last_name=last)
        UserRole.objects.create(user=u, role=Role.objects.get(code=role))
        for b in branches:
            UserBranch.objects.create(user=u, branch=b)
        return u

    def opportunity(self, name, contact, email, phone, revenue, branch, owner, to_stage="new", lost=""):
        opp = Opportunity.objects.create(name=name, contact_name=contact, contact_email=email, contact_phone=phone,
                                         expected_revenue=D(revenue), branch=branch, owner=owner, created_by=owner)
        for stage in crm.OPEN_STAGES[1:crm.OPEN_STAGES.index(to_stage) + 1] if to_stage != "lost" else []:
            opp = crm.change_opp_stage(opp, stage, owner)
        if to_stage == "lost":
            opp = crm.change_opp_stage(opp, "lost", owner, lost)
        return opp

    def quote(self, seller, branch, client, lines, opportunity=None, valid=30):
        items = [{"description": t, "quantity": D(q), "unit": u, "unit_price": D(p), "tax": tax}
                 for t, q, u, p, tax in lines]
        return sales.create_quote(seller, items, client=client, branch=branch, opportunity=opportunity,
                                  valid_until=d(valid), currency="USD", payment_terms="30 days")

    # ------------------------------------------------------------------ data

    def seed(self, pw):
        self.pw = pw
        org = Organization.objects.create(name="Horizon Group Ltd", company_code="HZN", email="info@horizon.example",
                                          phone="+252 61 000 0000", address="Maka Al Mukarama Road, Mogadishu")
        mog = Branch.objects.create(organization=org, name="Mogadishu", branch_code="MOG", email="mogadishu@horizon.example",
                                    phone="+252 61 000 0001", address="Maka Al Mukarama Road, Mogadishu")
        hga = Branch.objects.create(organization=org, name="Hargeisa", branch_code="HGA", email="hargeisa@horizon.example",
                                    phone="+252 63 000 0001", address="Independence Avenue, Hargeisa")
        nbo = Branch.objects.create(organization=org, name="Nairobi", branch_code="NBO", email="nairobi@horizon.example",
                                    phone="+254 20 000 0001", address="Westlands, Nairobi")

        # ---- people: every branch has a Sales Manager, a Project Manager, Finance, HR and employees in each department
        eng = Department.objects.create(organization=org, name="Engineering", code="ENG")
        hrd = Department.objects.create(organization=org, name="Human Resources", code="HR")
        sal = Department.objects.create(organization=org, name="Sales", code="SAL")
        fnd = Department.objects.create(organization=org, name="Finance", code="FIN")
        unit = {"sales": sal, "finance": fnd, "project": eng, "hr": hrd}
        dept_of_role = {"hr": "hr", "sales_manager": "sales", "finance": "finance", "project_manager": "project"}
        PEOPLE = [   # username, role, branch, first, last, department (for Employees), position
            ("hr", "hr", mog, "Hodan", "Hassan", None, "HR Officer"),
            ("sales_manager", "sales_manager", mog, "Mariam", "Manager", None, "Sales Manager"),
            ("sales", "employee", mog, "Samir", "Sales", "sales", "Account Executive"),
            ("sales2", "employee", mog, "Sagal", "Warsame", "sales", "Account Executive"),
            ("finance", "finance", mog, "Farah", "Finance", None, "Accountant"),
            ("finance_clerk", "employee", mog, "Fadumo", "Clerk", "finance", "Accounts Clerk"),
            ("pm", "project_manager", mog, "Pavel", "Project", None, "Project Manager"),
            ("employee", "employee", mog, "Eman", "Employee", "project", "Developer"),
            ("hr_hargeisa", "hr", hga, "Hibaaq", "Hargeisa", None, "HR Officer"),
            ("sm_hargeisa", "sales_manager", hga, "Mahad", "Hargeisa", None, "Sales Manager"),
            ("sales_hargeisa", "employee", hga, "Hamza", "Hargeisa", "sales", "Account Executive"),
            ("finance_hargeisa", "finance", hga, "Faysal", "Hargeisa", None, "Accountant"),
            ("clerk_hargeisa", "employee", hga, "Caasha", "Hargeisa", "finance", "Accounts Clerk"),
            ("pm_hargeisa", "project_manager", hga, "Polad", "Hargeisa", None, "Project Manager"),
            ("dev_hargeisa", "employee", hga, "Daud", "Hargeisa", "project", "Developer"),
            ("hr_nairobi", "hr", nbo, "Halima", "Nairobi", None, "HR Officer"),
            ("sm_nairobi", "sales_manager", nbo, "Musa", "Nairobi", None, "Sales Manager"),
            ("sales_nairobi", "employee", nbo, "Njeri", "Nairobi", "sales", "Account Executive"),
            ("finance_nairobi", "finance", nbo, "Faith", "Nairobi", None, "Accountant"),
            ("clerk_nairobi", "employee", nbo, "Chebet", "Nairobi", "finance", "Accounts Clerk"),
            ("pm_nairobi", "project_manager", nbo, "Peter", "Nairobi", None, "Project Manager"),
            ("dev_nairobi", "employee", nbo, "Daniel", "Nairobi", "project", "Developer"),
        ]
        admin = self.mk("admin", "super_admin", [], "Amina", "Admin")
        users, emps = {}, {}
        for i, (username, role, branch, first, last, dept, position) in enumerate(PEOPLE, start=1):
            u = users[username] = self.mk(username, role, [branch], first, last)
            dept = dept or dept_of_role[role]
            emps[username] = Employee.objects.create(
                employee_number=f"EMP-{i:03d}", first_name=first, last_name=last, email=u.email,
                phone=f"+252 61 555 01{i:02d}", department=unit[dept], work_department=dept, branch=branch,
                position=position, hire_date=d(-400 + i * 10), user=u)
        dev2 = Employee.objects.create(employee_number=f"EMP-{len(PEOPLE) + 1:03d}", first_name="Deeq", last_name="Abdi",
                                       email="deeq@omnios.test", department=eng, work_department="project", branch=mog,
                                       position="Developer", hire_date=d(-200))
        self.emps, self.dev2, self.users = emps, dev2, users
        hr, seller, manager, finance = users["hr"], users["sales"], users["sales_manager"], users["finance"]
        pm, employee, sales_hga, sales_nbo = users["pm"], users["employee"], users["sales_hargeisa"], users["sales_nairobi"]
        for branch, sm in ((mog, manager), (hga, users["sm_hargeisa"]), (nbo, users["sm_nairobi"])):
            branch.manager = sm           # the branch manager decides time off
            branch.save()

        # ---- taxes per branch (Super Admin) ----
        vat_mog = Tax.objects.create(name="VAT", rate=D("5"), branch=mog)
        svc_mog = Tax.objects.create(name="Service tax", rate=D("10"), branch=mog)
        Tax.objects.create(name="Old levy", rate=D("2"), branch=mog, active=False)
        vat_hga = Tax.objects.create(name="Sales tax", rate=D("5"), branch=hga)
        vat_nbo = Tax.objects.create(name="VAT", rate=D("16"), branch=nbo)



        vacancy = JobVacancy.objects.create(title="Backend Developer", department=eng, branch=mog, status="open",
                                            description="Django and PostgreSQL", openings=2, created_by=hr)
        for first, last, path in (("Ayaan", "Ali", ["screening", "interview"]), ("Bilal", "Bare", ["screening"]), ("Cadey", "Cumar", [])):
            cand = Candidate.objects.create(first_name=first, last_name=last, email=f"{first.lower()}@cand.test", branch=mog, source="Website")
            app = RecruitmentApplication.objects.create(candidate=cand, vacancy=vacancy, branch=mog)
            for stage in path:
                extra = {"interview_at": timezone.now() + datetime.timedelta(days=3)} if stage == "interview" else {}
                rec.change_stage(app, stage, hr, **extra)

        # ---- CRM: leads ----
        def lead(name, company, owner=seller, branch=mog):
            return Lead.objects.create(name=name, company_name=company, email=f"{name.lower().replace(' ', '.')}@lead.test",
                                       phone="+252 61 555 0100", source="Website", branch=branch, owner=owner, created_by=owner)
        lead("Nur Omar", "Nur Trading")
        crm.change_status(lead("Bashir Jama", "Bashir Logistics"), "contacted", seller)
        crm.mark_unqualified(lead("Oday Said", "Oday Imports"), seller, "Budget too low")
        lead("Hibo Warsame", "Berbera Ports", owner=sales_hga, branch=hga)
        lead("Wanjiru Kamau", "Kilimani Foods", owner=sales_nbo, branch=nbo)

        # ---- CRM: the kanban, every column filled ----
        op = self.opportunity
        op("Warehouse scanners", "Nur Omar", "nur@nurtrading.test", "+252 61 555 0201", "4200", mog, seller)
        op("HR system pilot", "Asha Noor", "asha@daryeel.test", "+252 61 555 0202", "2600", mog, manager)
        op("Clinic booking app", "Dr. Faisal Yusuf", "faisal@shifa.test", "+252 61 555 0203", "9800", mog, seller, "qualified")
        op("School portal", "Ilhan Ahmed", "ilhan@hiil.test", "+252 61 555 0204", "7400", mog, seller, "proposition")
        op("Old bid", "Omar Ali", "omar@oldbid.test", "+252 61 555 0205", "700", mog, seller, "lost", "Chose a cheaper local vendor")
        foods = op("Foods ERP", "Sahan Yusuf", "sahan@sahanfoods.test", "+252 61 555 0206", "6000", mog, seller, "approved")
        energy = op("Energy monitoring", "Dalmar Nur", "dalmar@dalmarenergy.test", "+252 61 555 0207", "12000", mog, seller, "approved")
        fleet = op("Fleet tracking", "Ayaan Warsame", "ayaan@fleet.test", "+252 61 555 0208", "3000", mog, seller, "approved")
        op("Port logistics", "Hibo Warsame", "hibo@berbera.test", "+252 63 555 0301", "15000", hga, sales_hga, "qualified")
        hga_opp = op("Telecom billing", "Khadar Jama", "khadar@somtel.test", "+252 63 555 0302", "5200", hga, sales_hga, "approved")
        op("Supermarket POS", "Wanjiru Kamau", "wanjiru@kilimani.test", "+254 20 555 0401", "8800", nbo, sales_nbo, "proposition")
        op("Matatu fleet app", "Otieno Ouma", "otieno@matatu.test", "+254 20 555 0402", "3900", nbo, sales_nbo)

        # ---- Quotations in every state ----
        q = self.quote
        q(seller, mog, fleet.client, [("Tracker installation", "10", "hours", "120", vat_mog),
                                      ("Platform licence", "3", "months", "250", None)], fleet)                       # draft
        pending = q(seller, mog, energy.client, [("Monitoring sensors", "40", "pieces", "85", vat_mog),
                                                 ("Installation", "5", "days", "400", svc_mog)], energy)
        sales.submit(pending, seller)                                                                           # waiting approval
        rejected = q(seller, mog, energy.client, [("Consulting", "8", "days", "600", svc_mog)], energy)
        sales.submit(rejected, seller)
        sales.reject(rejected, manager, "Day rate is above the agreed framework; use 520.")
        expired = q(seller, mog, fleet.client, [("Feasibility study", "1", "pieces", "900", None)], fleet, valid=1)
        Quote.objects.filter(pk=expired.pk).update(valid_until=d(-3))
        sales.mark_expired()                                                                                    # expired

        # confirmed (1): the ERP project, handed over and worked on with timesheets
        erp = q(seller, mog, foods.client, [("ERP rollout", "100", "hours", "50", vat_mog),
                                            ("Training", "10", "hours", "120", svc_mog)], foods)
        sales.submit(erp, seller)
        sales.approve(erp, manager)
        # confirmed (2): invoiced from the order, partly paid
        portal = q(seller, mog, energy.client, [("Customer portal", "1", "pieces", "4500", vat_mog),
                                                ("Hosting", "12", "months", "60", None)], energy)
        sales.submit(portal, seller)
        sales.approve(portal, manager)
        # confirmed (3): waiting in Finance > Orders and in the PM hand-over list
        fleet_q = q(seller, mog, fleet.client, [("Fleet tracking rollout", "20", "hours", "110", vat_mog)], fleet)
        sales.submit(fleet_q, seller)
        sales.approve(fleet_q, manager)
        # Hargeisa: a quotation by a sales employee, confirmed by the branch's Sales Manager
        hq = q(sales_hga, hga, hga_opp.client, [("Billing integration", "15", "days", "300", vat_hga)], hga_opp)
        sales.submit(hq, sales_hga)
        sales.approve(hq, self.users["sm_hargeisa"])                         # the Sales Manager of Hargeisa confirms
        nbo_client = op("Matatu payments", "Achieng Odhiambo", "achieng@pay.test", "+254 20 555 0403", "2100",
                        nbo, sales_nbo, "approved").client
        q(sales_nbo, nbo, nbo_client, [("Payments module", "1", "pieces", "2100", vat_nbo)])

        # ---- Projects: PM takes over the ERP and portal hand-overs; the fleet one waits ----
        erp.refresh_from_db()
        portal.refresh_from_db()
        project = proj.take_over(erp.converted_project, pm)
        project = proj.plan_project(project, pm, d(-30), d(60), notes="Phase 1 by the end of next month.")
        proj.take_over(portal.converted_project, pm)              # taken over, still to plan (no dates yet)
        proj.add_member(project, emps["employee"], "Developer")
        proj.add_member(project, dev2, "Developer")
        project = proj.change_project_status(project, "active", pm)
        Project.objects.create(project_code=proj.next_project_code(), name="Mobile App", client=foods.client, branch=mog,
                               manager=pm, start_date=d(10), end_date=d(120), status="draft", created_by=pm)
        mine = emps["employee"]
        tasks = [Task.objects.create(project=project, title=t, assigned_employee=a, start_date=d(-25), due_date=due,
                                     priority=pri, created_by=pm, estimated_hours=D(hours))
                 for t, a, due, pri, hours in (("Requirements workshop", mine, d(-5), "high", "16"),
                                               ("Data migration", mine, d(20), "medium", "40"),
                                               ("Configuration", dev2, d(10), "medium", "24"),
                                               ("User training", dev2, d(40), "low", "12"))]
        proj.change_task_status(tasks[1], "in_progress", employee)
        for status in ("in_progress", "review", "completed"):
            proj.change_task_status(tasks[2], status, pm)
        for status in ("in_progress", "review"):
            proj.change_task_status(tasks[3], status, pm)
        # Deadlines with a time, subtasks and a custom stage on the ERP board
        for task, (days, hour) in zip(tasks, ((-5, 16), (20, 12), (10, 17), (40, 10))):
            task.refresh_from_db()                         # statuses and stages were changed by the services above
            task.deadline = timezone.make_aware(datetime.datetime.combine(d(days), datetime.time(hour, 0)))
            task.save(update_fields=["deadline", "updated_at"])
        for parent, subs in ((tasks[1], (("Map customer fields", 6, "8", True), ("Write import scripts", 12, "16", False),
                                        ("Dry run on a copy", 18, "6", False))),
                             (tasks[0], (("Interview the warehouse team", -9, "4", True), ("Write the summary", -6, "3", True)))):
            for title, days, hours, done in subs:
                Task.objects.create(project=project, parent=parent, title=title, assigned_employee=parent.assigned_employee,
                                    start_date=parent.start_date, estimated_hours=D(hours), priority=parent.priority,
                                    deadline=timezone.make_aware(datetime.datetime.combine(d(days), datetime.time(15, 0))),
                                    status="completed" if done else "todo", created_by=pm)
        testing = proj.add_stage(project, pm, "Testing")                      # a stage the PM added
        proj.move_task(tasks[3], testing, pm)                                 # keeps its status (review)
        self.project, self.tasks = project, tasks
        # Hargeisa: its PM takes over the confirmed quotation and assigns work to the branch's project employee
        hq.refresh_from_db()
        pm_h, dev_h = self.users["pm_hargeisa"], self.emps["dev_hargeisa"]
        hp = proj.take_over(hq.converted_project, pm_h)
        hp = proj.plan_project(hp, pm_h, d(-15), d(45))
        proj.add_member(hp, dev_h, "Developer")
        hp = proj.change_project_status(hp, "active", pm_h)
        for title, start, due, hours in (("Billing data mapping", -10, -1, "20"), ("Integration tests", 0, 12, "30")):
            Task.objects.create(project=hp, title=title, assigned_employee=dev_h, start_date=d(start), due_date=d(due),
                                estimated_hours=D(hours), priority="high", created_by=pm_h)

        sheets = [Timesheet.objects.create(employee=mine, project=project, task=tasks[2 if i < 4 else 1],
                                           work_date=d(-i), hours=D("8"), description=f"Work day {i}")
                  for i in range(1, 8)]
        for ts in sheets[:5]:
            tsv.submit(ts, employee)
            tsv.approve(ts, pm)
        tsv.submit(sheets[5], employee)           # waiting for review; sheets[6] stays a draft

        # ---- Finance: bank accounts, then the timesheet path and the order path ----
        banks = {}
        openings = {"Mogadishu": ("12500.00", "4800.00"), "Hargeisa": ("3200.00", "1500.00"), "Nairobi": ("2100.00", "900.00")}
        for branch in Branch.objects.all():
            my_bank, salaam = openings.get(branch.name, ("1000.00", "500.00"))
            for name, number, opening in (("My Bank", f"MB-{branch.branch_code}-0001", my_bank),
                                          ("Salaam Bank", f"SB-{branch.branch_code}-0001", salaam)):
                banks[(branch.name, name)] = BankAccount.objects.create(
                    name=name, account_number=number, currency="USD", branch=branch,
                    opening_balance=D(opening), created_by=admin)
        mog_bank, mog_salaam = banks[("Mogadishu", "My Bank")], banks[("Mogadishu", "Salaam Bank")]
        inv1 = fin.create_invoice(finance, [sheets[0].id, sheets[1].id, sheets[2].id], D("60.00"), project=project,
                                  due_date=d(20), currency="USD", tax_rate=D("5"), notes="Extra hours, phase 1")
        fin.issue(inv1, finance)
        paid = fin.record_payment(finance, inv1, D("400"), "bank_transfer", "BT-1001", d(-1), bank_account=mog_bank)
        fin.reconcile_payment(paid, finance)
        fin.record_payment(finance, inv1, D("100"), "mobile_money", "MM-77", d(0), bank_account=mog_salaam,
                           initial_status="pending")
        inv2 = fin.create_invoice(finance, [sheets[3].id, sheets[4].id], D("60.00"), project=project,
                                  issue_date=d(-45), due_date=d(-15), currency="USD", notes="Overdue example")
        fin.issue(inv2, finance)
        fin.mark_overdue()

        portal_fo = FinanceOrder.objects.get(sales_order__quote=portal)
        inv3 = fin.create_invoice_from_order(portal_fo, finance, due_date=d(25), notes="Customer portal, as ordered")
        fin.issue(inv3, finance)
        p3 = fin.record_payment(finance, inv3, D("2000"), "bank_transfer", "BT-2040", d(-2), bank_account=mog_salaam)
        fin.reconcile_payment(p3, finance)
        # Payment status examples: inv1 Partial (400 confirmed, 100 pending), inv2 Unpaid (and overdue),
        # inv3 (the order path) Paid: the rest of its balance arrives in My Bank.
        inv3.refresh_from_db()
        fin.record_payment(finance, inv3, inv3.balance, "mobile_money", "MM-2041", d(-1), bank_account=mog_bank)
        # Hargeisa: the confirmed billing-integration order is invoiced and issued, not paid yet (Unpaid, not overdue)
        hga_fo = FinanceOrder.objects.get(sales_order__quote=hq)
        inv4 = fin.create_invoice_from_order(hga_fo, self.users["finance_hargeisa"], due_date=d(30),
                                             notes="Billing integration, as ordered")
        fin.issue(inv4, self.users["finance_hargeisa"])

        self.project = project
        self.after_phase_a(locals())
        return [admin, *users.values()]

    def after_phase_a(self, ctx):
        self.seed_hr(ctx)
        self.seed_activities(ctx)
        self.seed_ratings()
        # a quotation whose customer was typed into the form (created with the quotation)
        sales.create_quote(ctx["seller"], [{"description": "Courier tracking app", "quantity": D("1"), "unit": "pieces",
                                            "unit_price": D("2400"), "tax": ctx["vat_mog"]}],
                           new_customer={"name": "Kaah Express", "email": "ops@kaah.test", "phone": "+252 61 555 0311"},
                           branch=ctx["mog"], valid_until=d(21), currency="USD", payment_terms="30 days")

    def seed_ratings(self):
        """Stars on the kanban cards (saved one by one so the audit log shows them)."""
        stars = {"Energy monitoring": 5, "Foods ERP": 4, "Clinic booking app": 4, "Port logistics": 5,
                 "School portal": 3, "Fleet tracking": 3, "Supermarket POS": 2, "Warehouse scanners": 2,
                 "Telecom billing": 1, "Old bid": 1}
        for opp in Opportunity.objects.filter(name__in=stars):
            opp.priority = stars[opp.name]
            opp.save(update_fields=["priority", "updated_at"])

    def seed_activities(self, ctx):
        """Planned follow-ups with a date and time on the kanban cards: some later today, one overdue, one done."""
        seller, manager = ctx["seller"], ctx["manager"]
        opps = {o.name: o for o in Opportunity.objects.all()}
        now = timezone.localtime()
        end_of_day = now.replace(hour=23, minute=59, second=0, microsecond=0)

        def later_today(minutes):          # still today and still in the future, whenever the seed runs
            due = min(now + datetime.timedelta(minutes=minutes), end_of_day)
            return due if due > now else now + datetime.timedelta(minutes=minutes)

        def at(days, hour, minute=0):
            return now.replace(hour=hour, minute=minute, second=0, microsecond=0) + datetime.timedelta(days=days)

        plan = [("Warehouse scanners", "call", "Call Nur about scanner volumes", later_today(90), seller),
                ("Clinic booking app", "meeting", "Demo the booking flow at the clinic", at(2, 10, 30), seller),
                ("School portal", "email", "Send the revised proposal", later_today(150), seller),
                ("HR system pilot", "todo", "Prepare pilot scope", at(5, 9), manager),
                ("Energy monitoring", "call", "Follow up on the pending quotation", at(1, 14, 15), seller),
                ("Port logistics", "meeting", "Site visit in Berbera", at(3, 8, 30), ctx["sales_hga"])]
        for name, kind, text, due, who in plan:
            crm.schedule_activity(opps[name], who, kind, text, due)
        late = crm.schedule_activity(opps["School portal"], seller, "call", "Confirm the decision date", at(1, 11))
        Activity.objects.filter(pk=late.pk).update(due_at=at(-2, 11))         # overdue example
        done = crm.schedule_activity(opps["Foods ERP"], seller, "email", "Send the signed order form", at(1, 9))
        crm.complete_activity(done, seller)

    def seed_hr(self, ctx):
        """Salaries and schedules, two weeks of attendance, time off, expenses and payroll."""
        emps, hr, finance, pm, employee = self.emps, ctx["hr"], ctx["finance"], ctx["pm"], ctx["employee"]
        by_role = {"hr": "1900", "sales_manager": "2600", "finance": "2000", "project_manager": "2800"}
        by_dept = {"sales": "1700", "finance": "1500", "project": "1500"}
        salary = {"hr": "1900", "sales": "1700", "sales_manager": "2600", "finance": "2000", "pm": "2800",
                  "employee": "1500", "sales_hargeisa": "1600", "sales_nairobi": "1650"}
        for username, emp in emps.items():
            u = self.users[username]
            role = next(iter(u.role_codes))
            emp.salary = D(salary.get(username) or by_role.get(role) or by_dept[emp.work_department])
            emp.save()
        self.dev2.salary = D("1450")
        self.dev2.work_start, self.dev2.work_end, self.dev2.hours_per_day = datetime.time(9), datetime.time(17), D("8")
        self.dev2.working_days = [0, 1, 2, 3, 4, 5]                       # six-day week
        self.dev2.save()

        tz = timezone.get_current_timezone()
        mine = emps["employee"]
        for back in range(1, 15):                                     # history: past two weeks
            day = TODAY - datetime.timedelta(days=back)
            for emp, late_every, early_every in ((mine, 4, 6), (self.dev2, 5, 7), (emps["pm"], 9, 11)):
                if not hrs.is_working_day(emp, day):
                    continue
                start = datetime.datetime.combine(day, emp.work_start, tzinfo=tz)
                late = back % late_every == 0
                early = back % early_every == 0
                cin = start + datetime.timedelta(minutes=25 if late else -5)
                cout = datetime.datetime.combine(day, emp.work_end, tzinfo=tz) - datetime.timedelta(minutes=50 if early else -10)
                Attendance.objects.create(employee=emp, date=day, check_in=cin, check_out=cout, is_late=late,
                                          left_early=early,
                                          worked_hours=money(D((cout - cin).total_seconds()) / D(3600)))

        # time off: approved annual (future), pending sick, rejected other, and last month's unpaid leave
        last_month = (TODAY.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
        def weekday_on_or_after(day):
            while day.weekday() > 4:
                day += datetime.timedelta(days=1)
            return day
        unpaid_day = weekday_on_or_after(last_month + datetime.timedelta(days=9))
        unpaid = hrs.request_time_off(employee, "unpaid", unpaid_day, unpaid_day, "Personal errand")
        hrs.decide_time_off(unpaid, hr, True)
        annual_start = weekday_on_or_after(d(21))
        annual = hrs.request_time_off(employee, "annual", annual_start, annual_start + datetime.timedelta(days=2), "Family visit")
        hrs.decide_time_off(annual, hr, True)
        hrs.request_time_off(ctx["seller"], "sick", weekday_on_or_after(d(2)), weekday_on_or_after(d(2)), "Dentist")
        rejected = hrs.request_time_off(pm, "other", weekday_on_or_after(d(5)), weekday_on_or_after(d(5)), "Conference")
        hrs.decide_time_off(rejected, hr, False, "Go-live week for the ERP project")

        # expenses: on the ERP project (PM approves), and general ones (HR approves)
        def expense(who, days_ago, category, amount, text, project=None):
            return Expense.objects.create(employee=emps[who.username], date=d(-days_ago), category=category, amount=D(amount),
                                          currency="USD", description=text, project=project)
        e1 = expense(employee, 6, "transport", "18.50", "Taxi to Sahan Foods workshop", self.project)
        hrs.submit_expense(e1, employee)                                              # waiting for the PM
        e2 = expense(employee, 12, "meals", "42.00", "Team lunch during data migration", self.project)
        hrs.submit_expense(e2, employee)
        hrs.decide_expense(e2, pm, True)
        hrs.reimburse_expense(e2, finance, "BT-EXP-311")                              # reimbursed
        e3 = expense(employee, 3, "supplies", "65.00", "USB-C dock")
        hrs.submit_expense(e3, employee)
        hrs.decide_expense(e3, hr, True)                                              # approved, to reimburse
        e4 = expense(employee, 9, "other", "120.00", "Online course")
        hrs.submit_expense(e4, employee)
        hrs.decide_expense(e4, hr, False, "Training is booked through HR, not claimed")  # rejected
        expense(employee, 1, "travel", "35.00", "Bus ticket to Afgoye site")            # draft
        e6 = expense(ctx["seller"], 4, "meals", "28.00", "Client coffee meeting")
        hrs.submit_expense(e6, ctx["seller"])                                         # waiting for HR

        # payroll (Mogadishu): last month confirmed, most paid; this month in draft
        mog_staff = Employee.objects.filter(branch=ctx["mog"], status="active")
        created, _ = hrs.generate_for_month(mog_staff, last_month, hr)
        for slip in created:
            slip = hrs.confirm_payslip(slip, hr)
            if slip.employee_id != self.dev2.id:
                hrs.pay_payslip(slip, finance)
        hrs.generate_for_month(mog_staff, TODAY.replace(day=1), hr)
