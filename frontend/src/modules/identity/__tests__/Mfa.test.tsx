import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse } from "axios";
import { LoginPage } from "../pages/LoginPage";
import { ActivatePage } from "../pages/ActivatePage";
import { SecurityPage } from "../pages/SecurityPage";
import * as mfa from "../mfa";
import * as identityApi from "../api";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 1.11: two-step sign-in screens. */

function apiError(status: number, message: string) {
  const response = {
    status,
    data: { error: { code: "unauthorized", message, details: null, request_id: "r" } },
  } as AxiosResponse;
  return new AxiosError("Request failed", "ERR_BAD_REQUEST", undefined, undefined, response);
}

const login = vi.fn();
const establishSession = vi.fn();

function auth(): AuthContextModule.AuthContextValue {
  return { status: "unauthenticated", user: null, login, establishSession, logout: vi.fn(), sessionExpired: false };
}

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/dashboard" element={<p>Dashboard home</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function signIn(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/email/i), "asha@example.com");
  await user.type(screen.getByLabelText("Password"), "Password123!");
  await user.click(screen.getByRole("button", { name: /sign in/i }));
}

describe("1.11 two-step sign-in at login", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    login.mockReset();
    establishSession.mockReset().mockResolvedValue(undefined);
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(auth());
  });

  it("asks for the app code and only then starts the session", async () => {
    const user = userEvent.setup();
    login.mockResolvedValue({ kind: "verify", token: "mfa-1" });
    const verify = vi.spyOn(mfa, "verifyMfa").mockResolvedValue({ access_token: "acc-1" });
    renderLogin();
    await signIn(user);

    expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
    expect(establishSession).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("Six-digit code"), "12a3456");
    await user.click(screen.getByRole("button", { name: "Verify" }));
    expect(verify).toHaveBeenCalledWith("mfa-1", { code: "123456" });
    expect(establishSession).toHaveBeenCalledWith("acc-1");
    expect(await screen.findByText("Dashboard home")).toBeInTheDocument();
  });

  it("takes a recovery code instead, and shows a wrong code's message", async () => {
    const user = userEvent.setup();
    login.mockResolvedValue({ kind: "verify", token: "mfa-2" });
    const verify = vi
      .spyOn(mfa, "verifyMfa")
      .mockRejectedValueOnce(apiError(401, "That code is not right."))
      .mockResolvedValueOnce({ access_token: "acc-2" });
    renderLogin();
    await signIn(user);

    await user.click(await screen.findByRole("button", { name: "Use a recovery code instead" }));
    await user.type(screen.getByLabelText("Recovery code"), " ABCD-EFGH ");
    await user.click(screen.getByRole("button", { name: "Verify" }));
    expect(await screen.findByText("That code is not right.")).toBeInTheDocument();
    expect(establishSession).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Verify" }));
    expect(verify).toHaveBeenLastCalledWith("mfa-2", { recovery_code: "ABCD-EFGH" });
    expect(establishSession).toHaveBeenCalledWith("acc-2");
  });

  it("sets it up during sign-in when the company requires it", async () => {
    const user = userEvent.setup();
    login.mockResolvedValue({ kind: "setup", token: "setup-1" });
    vi.spyOn(mfa, "startMfaAtLogin").mockResolvedValue({
      secret: "JBSWY3DPEHPK3PXP",
      otpauth_uri: "otpauth://totp/EMS%20Pro:asha?secret=JBSWY3DPEHPK3PXP",
    });
    const confirm = vi
      .spyOn(mfa, "confirmMfaAtLogin")
      .mockResolvedValue({ access_token: "acc-3", recovery_codes: ["AAAA-BBBB", "CCCC-DDDD"] });
    renderLogin();
    await signIn(user);

    expect(await screen.findByRole("heading", { name: "Set up two-step sign-in" })).toBeInTheDocument();
    expect(await screen.findByText("JBSW Y3DP EHPK 3PXP")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "open it in the app" })).toHaveAttribute(
      "href",
      "otpauth://totp/EMS%20Pro:asha?secret=JBSWY3DPEHPK3PXP",
    );
    await user.type(screen.getByLabelText("Six-digit code"), "654321");
    await user.click(screen.getByRole("button", { name: "Turn on and sign in" }));
    expect(confirm).toHaveBeenCalledWith("setup-1", "654321");
    expect(await screen.findByText("AAAA-BBBB")).toBeInTheDocument();
    // The recovery codes are shown before the session starts, so they are seen.
    expect(establishSession).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(establishSession).toHaveBeenCalledWith("acc-3");
  });
});

describe("1.11 activation when the company requires it", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    establishSession.mockReset().mockResolvedValue(undefined);
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(auth());
  });

  it("goes to the set-up step instead of signing in", async () => {
    const user = userEvent.setup();
    vi.spyOn(identityApi, "previewActivation").mockResolvedValue({
      first_name: "Ravi",
      last_name: null,
      email: "ravi@acme.com",
      company_name: "Acme",
      expires_at: new Date(Date.now() + 86_400_000).toISOString(),
    } as Awaited<ReturnType<typeof identityApi.previewActivation>>);
    vi.spyOn(identityApi, "activateAccount").mockResolvedValue({ mfa_setup_required: true, mfa_token: "setup-9" });
    const start = vi.spyOn(mfa, "startMfaAtLogin").mockResolvedValue({ secret: "ABCDEFGH", otpauth_uri: "otpauth://x" });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/activate/tok"]}>
          <Routes>
            <Route path="/activate/:token" element={<ActivatePage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await user.type(await screen.findByLabelText(/choose a username/i), "ravi");
    await user.type(screen.getByLabelText(/choose a password/i), "ValidPassword123!");
    await user.click(screen.getByRole("button", { name: /activate account/i }));
    expect(await screen.findByRole("heading", { name: "Set up two-step sign-in" })).toBeInTheDocument();
    expect(start).toHaveBeenCalledWith("setup-9");
    expect(establishSession).not.toHaveBeenCalled();
  });
});

describe("1.11 Sign-in security page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // The sessions card on this page reads the session for "Sign out everywhere".
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(auth());
  });

  function renderPage() {
    return render(
      <MemoryRouter>
        <SecurityPage />
      </MemoryRouter>,
    );
  }

  it("turns it on with the first code and shows the recovery codes", async () => {
    const user = userEvent.setup();
    vi.spyOn(mfa, "getMfaStatus").mockResolvedValue({ enabled: false, enabled_at: null, required: false, recovery_codes_left: 0 });
    vi.spyOn(mfa, "startMfa").mockResolvedValue({ secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://x" });
    const confirm = vi.spyOn(mfa, "confirmMfa").mockResolvedValue(["AAAA-1111", "BBBB-2222"]);
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Turn on" }));
    expect(await screen.findByText("JBSW Y3DP EHPK 3PXP")).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Confirm and turn on" });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText("Code from the app"), "111222");
    await user.click(button);
    expect(confirm).toHaveBeenCalledWith("111222");
    expect(await screen.findByText("AAAA-1111")).toBeInTheDocument();
  });

  it("turns it off with a code when the company does not require it", async () => {
    const user = userEvent.setup();
    vi.spyOn(mfa, "getMfaStatus").mockResolvedValue({
      enabled: true,
      enabled_at: "2026-12-01T00:00:00Z",
      required: false,
      recovery_codes_left: 7,
    });
    const disable = vi.spyOn(mfa, "disableMfa").mockResolvedValue(undefined);
    renderPage();
    expect(await screen.findByText(/7 recovery codes left/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Turn off" }));
    await user.type(screen.getByLabelText("Code from the app"), "333444");
    await user.click(screen.getByRole("button", { name: "Turn off two-step sign-in" }));
    expect(disable).toHaveBeenCalledWith({ code: "333444" });
  });

  it("offers no turn-off when the company requires it, but new recovery codes", async () => {
    const user = userEvent.setup();
    vi.spyOn(mfa, "getMfaStatus").mockResolvedValue({
      enabled: true,
      enabled_at: "2026-12-01T00:00:00Z",
      required: true,
      recovery_codes_left: 2,
    });
    const replace = vi.spyOn(mfa, "replaceRecoveryCodes").mockResolvedValue(["NEW1-CODE"]);
    renderPage();
    expect(await screen.findByText("Your company requires two-step sign-in.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Turn off" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New recovery codes" }));
    await user.type(screen.getByLabelText("Code from the app"), "555666");
    await user.click(screen.getByRole("button", { name: "Make new recovery codes" }));
    expect(replace).toHaveBeenCalledWith("555666");
    expect(await screen.findByText("NEW1-CODE")).toBeInTheDocument();
  });
});
