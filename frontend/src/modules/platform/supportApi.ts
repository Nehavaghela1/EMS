import { apiClient } from "../../app/api-client";

/** Package 19 (S46–S52). The company side never receives a destination: these types
 * have no field for one, because the server sends none. */

export type TicketStatus = "open" | "in_progress" | "waiting_on_company" | "resolved" | "closed";
export type DeliveryStatus = "pending" | "sent" | "failed";

export const STATUS_LABELS: Record<TicketStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  waiting_on_company: "Waiting on you",
  resolved: "Resolved",
  closed: "Closed",
};

export interface SupportCategory {
  key: string;
  label: string;
}

export interface SupportAttachment {
  id: string;
  file_name: string;
  file_size: number;
}

export interface SupportMessage {
  id: string;
  side: "company" | "support";
  author: string | null;
  body: string;
  created_at: string;
}

export interface SupportTicket {
  id: string;
  number: number;
  reference: string;
  subject: string;
  category: string;
  category_label: string;
  status: TicketStatus;
  raised_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface SupportTicketDetail extends SupportTicket {
  description: string;
  attachments: SupportAttachment[];
  messages: SupportMessage[];
}

export async function listSupportCategories(): Promise<SupportCategory[]> {
  const { data } = await apiClient.get<SupportCategory[]>("/support/categories");
  return data;
}

export async function listSupportTickets(): Promise<SupportTicket[]> {
  const { data } = await apiClient.get<SupportTicket[]>("/support/tickets");
  return data;
}

export async function getSupportTicket(id: string): Promise<SupportTicketDetail> {
  const { data } = await apiClient.get<SupportTicketDetail>(`/support/tickets/${id}`);
  return data;
}

export async function raiseSupportTicket(input: {
  subject: string;
  description: string;
  category: string;
  files: File[];
}): Promise<SupportTicketDetail> {
  const form = new FormData();
  form.append("subject", input.subject);
  form.append("description", input.description);
  form.append("category", input.category);
  for (const f of input.files) form.append("files", f);
  const { data } = await apiClient.post<SupportTicketDetail>("/support/tickets", form);
  return data;
}

export async function replyToSupportTicket(id: string, body: string): Promise<SupportTicketDetail> {
  const { data } = await apiClient.post<SupportTicketDetail>(`/support/tickets/${id}/messages`, { body });
  return data;
}

/* ---------- platform (super admin) ---------- */

export interface SupportDestination {
  company_id: string | null;
  company_name: string | null;
  email: string | null;
  phone: string | null;
  subject_template: string | null;
  body_template: string | null;
  updated_at: string | null;
}

export interface SupportConfig {
  platform: SupportDestination;
  overrides: SupportDestination[];
  placeholders: { name: string; description: string }[];
  default_subject: string;
  default_body: string;
}

export interface SupportDestinationInput {
  email: string | null;
  phone: string | null;
  subject_template: string | null;
  body_template: string | null;
}

export interface PlatformTicket extends Omit<SupportTicket, "category_label" | "updated_at"> {
  company_id: string;
  company_name: string;
  delivery_status: DeliveryStatus;
  delivery_attempts: number;
  delivery_error: string | null;
  last_attempt_at: string | null;
  delivered_at: string | null;
}

export interface PlatformTicketDetail extends PlatformTicket {
  description: string;
  attachments: SupportAttachment[];
  messages: SupportMessage[];
}

export async function getSupportConfig(): Promise<SupportConfig> {
  const { data } = await apiClient.get<SupportConfig>("/platform/support/config");
  return data;
}

export async function setSupportConfig(input: SupportDestinationInput): Promise<SupportConfig> {
  const { data } = await apiClient.put<SupportConfig>("/platform/support/config", input);
  return data;
}

export async function setSupportOverride(companyId: string, input: SupportDestinationInput): Promise<SupportConfig> {
  const { data } = await apiClient.put<SupportConfig>(`/platform/support/config/companies/${companyId}`, input);
  return data;
}

export async function removeSupportOverride(companyId: string): Promise<SupportConfig> {
  const { data } = await apiClient.delete<SupportConfig>(`/platform/support/config/companies/${companyId}`);
  return data;
}

export async function previewSupportTemplate(subject_template: string, body_template: string): Promise<{ subject: string; body: string }> {
  const { data } = await apiClient.post<{ subject: string; body: string }>("/platform/support/config/preview", {
    subject_template,
    body_template,
  });
  return data;
}

export async function listPlatformTickets(params: { delivery_status?: DeliveryStatus } = {}): Promise<PlatformTicket[]> {
  const { data } = await apiClient.get<PlatformTicket[]>("/platform/support/tickets", { params });
  return data;
}

export async function getPlatformTicket(id: string): Promise<PlatformTicketDetail> {
  const { data } = await apiClient.get<PlatformTicketDetail>(`/platform/support/tickets/${id}`);
  return data;
}

export async function replyAsSupport(id: string, body: string): Promise<PlatformTicketDetail> {
  const { data } = await apiClient.post<PlatformTicketDetail>(`/platform/support/tickets/${id}/messages`, { body });
  return data;
}

export async function setPlatformTicketStatus(id: string, status: TicketStatus): Promise<PlatformTicketDetail> {
  const { data } = await apiClient.put<PlatformTicketDetail>(`/platform/support/tickets/${id}/status`, { status });
  return data;
}

export async function retryPlatformTicket(id: string): Promise<PlatformTicketDetail> {
  const { data } = await apiClient.post<PlatformTicketDetail>(`/platform/support/tickets/${id}/retry`);
  return data;
}
