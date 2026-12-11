import { apiClient } from "../../app/api-client";

/** Two-step sign-in (package 1.11): an authenticator-app code, or a one-time recovery code. */

export type MfaChallengeKind = "verify" | "setup";

export interface MfaChallenge {
  kind: MfaChallengeKind;
  token: string;
}

/** What `/auth/login` and `/auth/activate` answer: tokens, or a second step. */
export interface LoginResult {
  access_token?: string;
  token_type?: string;
  mfa_required?: boolean;
  mfa_setup_required?: boolean;
  mfa_token?: string;
}

export function challengeFrom(result: LoginResult): MfaChallenge | null {
  if (!result.mfa_token) return null;
  return { kind: result.mfa_setup_required ? "setup" : "verify", token: result.mfa_token };
}

export interface MfaSecret {
  secret: string;
  otpauth_uri: string;
}

export interface MfaStatus {
  enabled: boolean;
  enabled_at: string | null;
  required: boolean;
  recovery_codes_left: number;
}

export type SecondFactor = { code: string } | { recovery_code: string };

// --- during sign-in (no session yet) ---

export async function verifyMfa(token: string, factor: SecondFactor): Promise<{ access_token: string }> {
  const { data } = await apiClient.post<{ access_token: string }>("/auth/mfa/verify", {
    mfa_token: token,
    ...factor,
  });
  return data;
}

export async function startMfaAtLogin(token: string): Promise<MfaSecret> {
  const { data } = await apiClient.post<MfaSecret>("/auth/mfa/setup/start", { mfa_token: token });
  return data;
}

export async function confirmMfaAtLogin(
  token: string,
  code: string,
): Promise<{ access_token: string; recovery_codes: string[] }> {
  const { data } = await apiClient.post<{ access_token: string; recovery_codes: string[] }>(
    "/auth/mfa/setup/confirm",
    { mfa_token: token, code },
  );
  return data;
}

// --- signed in ---

export async function getMfaStatus(): Promise<MfaStatus> {
  const { data } = await apiClient.get<MfaStatus>("/auth/mfa");
  return data;
}

export async function startMfa(): Promise<MfaSecret> {
  const { data } = await apiClient.post<MfaSecret>("/auth/mfa/start");
  return data;
}

export async function confirmMfa(code: string): Promise<string[]> {
  const { data } = await apiClient.post<{ recovery_codes: string[] }>("/auth/mfa/confirm", { code });
  return data.recovery_codes;
}

export async function disableMfa(factor: SecondFactor): Promise<void> {
  await apiClient.post("/auth/mfa/disable", factor);
}

export async function replaceRecoveryCodes(code: string): Promise<string[]> {
  const { data } = await apiClient.post<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes", { code });
  return data.recovery_codes;
}
