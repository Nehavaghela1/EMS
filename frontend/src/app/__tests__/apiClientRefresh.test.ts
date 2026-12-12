import { describe, it, expect, vi, beforeEach } from "vitest";
import axios, { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";

/**
 * The response interceptor's token refresh (E2E round 2): a refresh that is only
 * rate-limited (429) or cannot reach the server must not end the session; the request
 * fails with that error so the page can say "try again". Only a refresh the server
 * refuses (401) ends the session.
 */

type Reply = { status: number; data: unknown };
let replies: Record<string, Reply[]> = {};
const sent: string[] = [];

function fakeAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const key = `${(config.method ?? "get").toUpperCase()} ${config.url}`;
  sent.push(key);
  const reply = replies[key]?.shift();
  if (!reply) return Promise.reject(new AxiosError("Network Error", "ERR_NETWORK", config));
  const response = { status: reply.status, statusText: "", data: reply.data, headers: {}, config } as AxiosResponse;
  if (reply.status >= 400) {
    return Promise.reject(new AxiosError(`Request failed with status code ${reply.status}`, "ERR_BAD_REQUEST", config, null, response));
  }
  return Promise.resolve(response);
}

async function loadClient() {
  vi.resetModules();
  axios.defaults.adapter = fakeAdapter;
  const mod = await import("../api-client");
  const expired = vi.fn();
  mod.setOnSessionExpired(expired);
  mod.setAccessToken("old-token");
  return { ...mod, expired };
}

const err = (status: number, message: string) => ({ status, data: { error: { code: "x", message, details: null, request_id: "r" } } });

describe("api-client token refresh", () => {
  beforeEach(() => {
    replies = {};
    sent.length = 0;
  });

  it("a rate-limited refresh (429) fails the request but keeps the session", async () => {
    const { apiClient, expired, getAccessToken } = await loadClient();
    replies["PUT /companies/me/permissions"] = [err(401, "Token expired.")];
    replies["POST /auth/refresh"] = [err(429, "Too many requests.")];
    await expect(apiClient.put("/companies/me/permissions", { changes: [] })).rejects.toMatchObject({
      response: { status: 429 },
    });
    expect(expired).not.toHaveBeenCalled();
    expect(getAccessToken()).toBe("old-token");
  });

  it("a refresh that cannot reach the server keeps the session too", async () => {
    const { apiClient, expired } = await loadClient();
    replies["PUT /companies/me/permissions"] = [err(401, "Token expired.")];
    await expect(apiClient.put("/companies/me/permissions", {})).rejects.toBeInstanceOf(AxiosError);
    expect(expired).not.toHaveBeenCalled();
  });

  it("a refresh the server refuses (401) ends the session", async () => {
    const { apiClient, expired, getAccessToken } = await loadClient();
    replies["PUT /companies/me/permissions"] = [err(401, "Token expired.")];
    replies["POST /auth/refresh"] = [err(401, "Invalid refresh token.")];
    await expect(apiClient.put("/companies/me/permissions", {})).rejects.toBeInstanceOf(AxiosError);
    expect(expired).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBeNull();
  });

  it("a successful refresh retries the request with the new token", async () => {
    const { apiClient, expired } = await loadClient();
    replies["PUT /companies/me/permissions"] = [err(401, "Token expired."), { status: 200, data: { ok: true } }];
    replies["POST /auth/refresh"] = [{ status: 200, data: { access_token: "new-token" } }];
    const res = await apiClient.put("/companies/me/permissions", {});
    expect(res.data).toEqual({ ok: true });
    expect(sent).toEqual(["PUT /companies/me/permissions", "POST /auth/refresh", "PUT /companies/me/permissions"]);
    expect(expired).not.toHaveBeenCalled();
  });
});
