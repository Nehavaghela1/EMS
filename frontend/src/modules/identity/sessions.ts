import { apiClient } from "../../app/api-client";

/** Your own signed-in devices (package 1.10). */
export interface SignedInSession {
  id: string;
  device_info: string | null;
  ip_address: string | null;
  signed_in_at: string;
  expires_at: string;
  current: boolean;
}

export async function listSessions(): Promise<SignedInSession[]> {
  const { data } = await apiClient.get<SignedInSession[]>("/auth/sessions");
  return data;
}

export async function signOutSession(id: string): Promise<void> {
  await apiClient.delete(`/auth/sessions/${id}`);
}

/** Ends every session of the signed-in person, this device included. */
export async function signOutEverywhere(): Promise<void> {
  await apiClient.post("/auth/logout-all");
}
