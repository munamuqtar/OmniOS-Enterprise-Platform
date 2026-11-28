// The six roles, in this order. Super Admin creates every role; Employees also get a department.
export const ROLE_ORDER = ["super_admin", "hr", "sales_manager", "finance", "project_manager", "employee"];
export const DEPARTMENTS = [
  { value: "sales", label: "Sales" }, { value: "finance", label: "Finance" }, { value: "project", label: "Project" },
  { value: "hr", label: "HR" }, { value: "other", label: "Other" },
];
export const departmentLabel = (v) => DEPARTMENTS.find((d) => d.value === v)?.label ?? "—";
