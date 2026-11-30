import DashboardPage from "../pages/dashboard/DashboardPage";
import LeadsPage from "../pages/crm/LeadsPage";
import LeadDetailPage from "../pages/crm/LeadDetailPage";
import ClientsPage from "../pages/crm/ClientsPage";
import ClientDetailPage from "../pages/crm/ClientDetailPage";
import OpportunitiesPage from "../pages/crm/OpportunitiesPage";
import QuotationsPage from "../pages/sales/QuotationsPage";
import QuoteFormPage from "../pages/sales/QuoteFormPage";
import QuoteDetailPage from "../pages/sales/QuoteDetailPage";
import ProjectsPage from "../pages/projects/ProjectsPage";
import ProjectDetailPage from "../pages/projects/ProjectDetailPage";
import TasksPage from "../pages/projects/TasksPage";
import TimesheetsPage from "../pages/projects/TimesheetsPage";
import InvoicesPage from "../pages/finance/InvoicesPage";
import InvoiceFormPage from "../pages/finance/InvoiceFormPage";
import InvoiceDetailPage from "../pages/finance/InvoiceDetailPage";
import PaymentsPage from "../pages/finance/PaymentsPage";
import AccountsPage from "../pages/finance/AccountsPage";
import AccountDetailPage from "../pages/finance/AccountDetailPage";
import EmployeesPage from "../pages/hr/EmployeesPage";
import EmployeeDetailPage from "../pages/hr/EmployeeDetailPage";
import RecruitmentPage from "../pages/hr/RecruitmentPage";
import CandidateDetailPage from "../pages/hr/CandidateDetailPage";
import ApplicationDetailPage from "../pages/hr/ApplicationDetailPage";
import OrganizationPage from "../pages/settings/OrganizationPage";
import BranchesPage from "../pages/settings/BranchesPage";
import UsersPage from "../pages/settings/UsersPage";
import AuditLogsPage from "../pages/system/AuditLogsPage";
import { Navigate } from "react-router-dom";
import ParamRedirect from "../components/common/ParamRedirect";
import OrdersPage from "../pages/sales/OrdersPage";
import OrderDetailPage from "../pages/sales/OrderDetailPage";
import FinanceOrdersPage from "../pages/finance/FinanceOrdersPage";
import TaxesPage from "../pages/settings/TaxesPage";
import HandoversPage from "../pages/projects/HandoversPage";
import { Banknote, Bell, CalendarCheck, Clock, ListChecks, Plane, Receipt, User } from "lucide-react";
import MyProfilePage from "../pages/me/MyProfilePage";
import MyAttendancePage from "../pages/me/MyAttendancePage";
import MyTimeOffPage from "../pages/me/MyTimeOffPage";
import MyExpensesPage from "../pages/me/MyExpensesPage";
import MyPayslipsPage from "../pages/me/MyPayslipsPage";
import NotificationsPage from "../pages/system/NotificationsPage";
import AttendancePage from "../pages/hr/AttendancePage";
import TimeOffPage from "../pages/hr/TimeOffPage";
import ExpensesPage from "../pages/hr/ExpensesPage";
import PayrollPage from "../pages/hr/PayrollPage";


// roles: who may open the route (null = any signed-in user, [] = Super Admin only, ["hr"] = HR and Super Admin).
// navRoles: who sees it in the sidebar, when that is narrower than who may open it from a link.
// exactRoles: sidebar only for users who really hold one of these roles (Super Admin does not see "My ..." pages).
// departments: sidebar only for employees of these departments (sales, finance, project, hr, other).
// The roles also accept the work areas from the server: "sales" (Sales Manager and Sales employees),
// "project_team" and "finance_team" (Project and Finance employees).
const MINE = ["employee"];
export const SCREENS = [
  { label: "Dashboard", path: "/dashboard", group: "", roles: null, element: <DashboardPage /> },
  { label: "My profile", path: "/me/profile", group: "", roles: null, exactRoles: MINE, icon: User, element: <MyProfilePage /> },
  { label: "My tasks", path: "/my/tasks", group: "", roles: ["employee"], exactRoles: MINE, departments: ["project"], icon: ListChecks, element: <TasksPage /> },
  { label: "My timesheets", path: "/my/timesheets", group: "", roles: ["employee"], exactRoles: MINE, departments: ["project"], icon: Clock, element: <TimesheetsPage /> },
  { label: "My attendance", path: "/me/attendance", group: "", roles: null, exactRoles: MINE, icon: CalendarCheck, element: <MyAttendancePage /> },
  { label: "My time off", path: "/me/time-off", group: "", roles: null, exactRoles: MINE, icon: Plane, element: <MyTimeOffPage /> },
  { label: "My expenses", path: "/me/expenses", group: "", roles: null, exactRoles: MINE, icon: Receipt, element: <MyExpensesPage /> },
  { label: "My payslips", path: "/me/payslips", group: "", roles: null, exactRoles: MINE, icon: Banknote, element: <MyPayslipsPage /> },
  { label: "Notifications", path: "/notifications", group: "", roles: null, exactRoles: MINE, icon: Bell, element: <NotificationsPage /> },

  { label: "Employees", path: "/hr/employees", group: "HR", roles: null, navRoles: ["hr"], element: <EmployeesPage /> },
  { label: "Attendance", path: "/hr/attendance", group: "HR", roles: ["hr"], element: <AttendancePage /> },
  { label: "Time off", path: "/hr/time-off", group: "HR", roles: ["hr", "sales"], navRoles: ["hr"], element: <TimeOffPage /> },
  { label: "Expenses", path: "/hr/expenses", group: "HR", roles: ["hr"], element: <ExpensesPage mode="hr" /> },
  { label: "Payroll", path: "/hr/payroll", group: "HR", roles: ["hr"], element: <PayrollPage mode="hr" /> },
  { label: "Recruitment", path: "/hr/recruitment", group: "HR", roles: ["hr"], element: <RecruitmentPage /> },

  { label: "Leads", path: "/crm/leads", group: "CRM", roles: ["sales"], element: <LeadsPage /> },
  { label: "Opportunities", path: "/crm/opportunities", group: "CRM", roles: ["sales"], element: <OpportunitiesPage /> },

  { label: "Quotations", path: "/sales/quotations", group: "Sales", roles: ["sales", "finance"], navRoles: ["sales"], element: <QuotationsPage /> },
  { label: "Orders", path: "/sales/orders", group: "Sales", roles: ["sales", "finance", "project_manager"], navRoles: ["sales"], element: <OrdersPage /> },
  { label: "Customers", path: "/sales/customers", group: "Sales", roles: ["sales", "finance", "project_manager"], navRoles: ["sales"], element: <ClientsPage /> },

  { label: "Projects", path: "/projects", group: "Projects", roles: ["project_manager", "sales", "finance", "employee"], navRoles: ["project_manager"], element: <ProjectsPage /> },
  { label: "Hand-overs", path: "/projects/handovers", group: "Projects", roles: ["project_manager"], element: <HandoversPage /> },
  { label: "Tasks", path: "/tasks", group: "Projects", roles: ["project_manager", "sales", "employee"], navRoles: ["project_manager"], element: <TasksPage /> },
  { label: "Timesheets", path: "/timesheets", group: "Projects", roles: ["employee", "project_manager", "hr", "finance"], navRoles: ["project_manager"], element: <TimesheetsPage /> },

  { label: "Accounts", path: "/finance/accounts", group: "Finance", roles: ["finance"], element: <AccountsPage /> },     // Super Admin and Finance role
  { label: "Invoices", path: "/finance/invoices", group: "Finance", roles: ["finance", "finance_team", "sales_manager", "project_manager"], navRoles: ["finance", "finance_team"], element: <InvoicesPage /> },
  { label: "Payments", path: "/finance/payments", group: "Finance", roles: ["finance", "finance_team"], element: <PaymentsPage /> },
  { label: "Orders", path: "/finance/orders", group: "Finance", roles: ["finance", "finance_team"], element: <FinanceOrdersPage /> },
  { label: "Expenses", path: "/finance/expenses", group: "Finance", roles: ["finance"], element: <ExpensesPage mode="finance" /> },
  { label: "Payroll", path: "/finance/payroll", group: "Finance", roles: ["finance"], element: <PayrollPage mode="finance" /> },

  { label: "Organization", path: "/settings/organization", group: "Settings", roles: [], element: <OrganizationPage /> },
  { label: "Branches", path: "/settings/branches", group: "Settings", roles: [], element: <BranchesPage /> },
  { label: "Users", path: "/settings/users", group: "Settings", roles: [], element: <UsersPage /> },
  { label: "Taxes", path: "/settings/taxes", group: "Settings", roles: [], element: <TaxesPage /> },
  { label: "Audit Logs", path: "/audit-logs", group: "System", roles: ["hr", "finance", "project_manager"], element: <AuditLogsPage /> },
];

// Detail and form pages. They are not in the sidebar, but they are guarded the same way.
export const EXTRA_ROUTES = [
  { path: "/crm/leads/:id", roles: ["sales"], element: <LeadDetailPage /> },
  { path: "/crm/clients", roles: ["sales", "finance", "project_manager"], element: <Navigate to="/sales/customers" replace /> },
  { path: "/crm/clients/:id", roles: ["sales", "finance", "project_manager"], element: <ParamRedirect to="/sales/customers/:id" /> },
  { path: "/sales/customers/:id", roles: ["sales", "finance", "project_manager"], element: <ClientDetailPage /> },
  { path: "/sales/orders/:id", roles: ["sales", "finance", "project_manager"], element: <OrderDetailPage /> },
  { path: "/sales/quotations/new", roles: ["sales"], element: <QuoteFormPage /> },
  { path: "/sales/quotations/:id/edit", roles: ["sales"], element: <QuoteFormPage /> },
  { path: "/sales/quotations/:id", roles: ["sales", "finance"], element: <QuoteDetailPage /> },
  { path: "/projects/:id", roles: ["project_manager", "sales", "finance", "employee"], element: <ProjectDetailPage /> },
  { path: "/finance/invoices/new", roles: ["finance"], element: <InvoiceFormPage /> },
  { path: "/finance/accounts/:id", roles: ["finance"], element: <AccountDetailPage /> },
  { path: "/finance/invoices/:id", roles: ["finance", "finance_team", "sales_manager", "project_manager"], element: <InvoiceDetailPage /> },
  { path: "/hr/employees/:id", roles: null, element: <EmployeeDetailPage /> },
  { path: "/hr/recruitment/applications/:id", roles: ["hr"], element: <ApplicationDetailPage /> },
  { path: "/hr/recruitment/candidates/:id", roles: ["hr"], element: <CandidateDetailPage /> },
];

/** Sidebar visibility: exactRoles, else navRoles, else the route roles. Super Admin passes navRoles and roles. */
export const inNav = (s, hasRole, user) => {
  if (s.departments && !s.departments.includes(user?.work_department)) return false;
  if (s.exactRoles) return s.exactRoles.some((r) => user?.roles?.includes(r));
  return s.navRoles ? hasRole(...s.navRoles) : !s.roles || hasRole(...s.roles);
};

export const screenFor = (pathname) =>
  [...SCREENS].sort((a, b) => b.path.length - a.path.length)
    .find((s) => pathname === s.path || pathname.startsWith(`${s.path}/`));

/** May this user open the page at `path`? The same rule as the route guard (Guard in guards.jsx). */
export const canOpen = (path, hasRole) => {
  const route = [...SCREENS, ...EXTRA_ROUTES].find((s) => s.path === path);
  return Boolean(route) && (!route.roles || hasRole(...route.roles));
};
