import { http } from "@/utils/http";

export type TicketRow = {
  id: string;
  ticket_no: string;
  ticket_type_code: string;
  ticket_type_name: string;
  title: string;
  description?: string;
  priority_code: string;
  priority_name: string;
  status_code: string;
  status_name: string;
  current_owner_user_id?: string;
  requester_name?: string;
  due_at?: string;
  version_no: number;
  created_at: string;
  updated_at: string;
  assignments?: Array<{ id: string; user_id: string; role_code: string; user_name?: string; department_name?: string }>;
  events?: Array<{ id: string; event_type_code: string; note?: string; event_source_code: string; created_at: string }>;
  comments?: Array<{ id: string; content: string; author_name?: string; created_at: string }>;
};

export type TicketOptions = {
  statuses: Array<{ code: string; name: string }>;
  priorities: Array<{ code: string; name: string }>;
  types: Array<{ code: string; name: string; description: string }>;
  assignees: Array<{ id: string; name: string; department_name?: string | null }>;
};

type ApiResult<T> = { code: number; message: string; data: T };

export const listTickets = (params: Record<string, unknown>) =>
  http.request<ApiResult<{ items: TicketRow[]; total: number; page: number; page_size: number }>>("get", "/api/tkt/tickets", { params });
export const getTicketOptions = () => http.request<ApiResult<TicketOptions>>("get", "/api/tkt/options");
export const getTicket = (id: string) => http.request<ApiResult<TicketRow>>("get", `/api/tkt/tickets/${id}`);
export const createTicket = (data: Record<string, unknown>) => http.request<ApiResult<TicketRow>>("post", "/api/tkt/tickets", { data });
export const actOnTicket = (id: string, data: Record<string, unknown>) => http.request<ApiResult<TicketRow>>("post", `/api/tkt/tickets/${id}/actions`, { data });
export const commentTicket = (id: string, data: Record<string, unknown>) => http.request<ApiResult<unknown>>("post", `/api/tkt/tickets/${id}/comments`, { data });
export const runTicketAutomationCheck = (id: string, data: Record<string, unknown> = {}) => http.request<ApiResult<{ decision_code: string; auto_completed: boolean; summary: string }>>("post", `/api/tkt/tickets/${id}/automation-check`, { data });
export const listTicketTypes = () => http.request<ApiResult<Array<{ code: string; name: string; description: string; automation_policy_key: string; source: string }>>>("get", "/api/tkt/types");
export const saveTicketType = (data: Record<string, unknown>) => http.request<ApiResult<unknown>>("put", "/api/tkt/types", { data });
