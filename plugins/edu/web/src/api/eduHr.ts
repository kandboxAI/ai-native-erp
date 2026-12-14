import { http } from "@/utils/http";
import type { Reply } from "@/api/position";

export type Employee = {
  id: string;
  org_id: string;
  employee_no: string;
  employee_name: string;
  employment_status_code: string;
};
export type Assignment = {
  id: string;
  position_name: string;
  is_primary: boolean;
  valid_from: string;
  valid_to: string | null;
};
export type HrSetup = {
  today: string;
  organizations: { id: string; name: string }[];
  employee_types: { code: string; name: string }[];
  employment_statuses: { code: string; name: string }[];
};
export type HirePerson = { id: string; name: string; org_id: string | null };
export const getHrSetup = () =>
  http.request<Reply<HrSetup>>("get", "/api/hr/setup");
export const listEmployees = (params: {
  page: number;
  page_size: number;
  keyword: string;
}) =>
  http.request<Reply<{ items: Employee[]; total: number }>>(
    "get",
    "/api/hr/employees",
    { params },
  );
export const listHirePeople = (query: string) =>
  http.request<Reply<HirePerson[]>>("get", "/api/hr/people", {
    params: { query },
  });
export const hireEmployee = (data: {
  org_id: string;
  user_id: string;
  employee_no: string;
  employee_type_code: string;
  hire_date: string;
}) =>
  http.request<Reply<{ id: string }>>("post", "/api/hr/employees", { data });
export const listEmployeeAssignments = (id: string) =>
  http.request<Reply<Assignment[]>>(
    "get",
    `/api/hr/employees/${id}/assignments`,
  );
export const listHrPositions = (org_id: string) =>
  http.request<Reply<{ id: string; position_name: string }[]>>(
    "get",
    "/api/hr/positions",
    { params: { org_id } },
  );
export const assignPosition = (data: {
  employee_id: string;
  position_id: string;
  is_primary: boolean;
}) =>
  http.request<Reply<{ id: string; department_id?: string }>>(
    "post",
    "/api/hr/assignments",
    { data },
  );
export const endAssignment = (id: string) =>
  http.request<Reply<{ department_id?: string | null }>>(
    "post",
    `/api/hr/assignments/${id}/end`,
  );

export const listUserEmployees = (userId: string) =>
  http.request<Reply<Employee[]>>("get", `/api/hr/users/${userId}/employees`);
