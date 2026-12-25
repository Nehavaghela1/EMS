import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiClient, setAccessToken, setOnSessionExpired } from "./api-client";
import { challengeFrom, type LoginResult, type MfaChallenge } from "../modules/identity/mfa";
import { setDateFormat } from "../shared/utils/date";

export type UserRole = "owner" | "employee" | "manager" | "hr_admin" | "super_admin";

export interface EmployeeSummary {
  id: string;
  employee_code: string;
  first_name: string;
  last_name: string | null;
  department_id: string | null;
  position: string | null;
  avatar_url?: string | null;
  avatar_raw_url?: string | null;
  avatar_crop_data?: { scale: number; rotate: number; pos: { x: number; y: number } } | null;
  avatar_visibility?: string;
  gender?: string | null;
}

export interface CurrentUser {
  id: string;
  email: string;
  role: UserRole;
  company_id: string;
  company_name?: string | null;
  company_code?: string | null;
  is_active: boolean;
  must_change_password: boolean;
  employee: EmployeeSummary | null;
  permissions: string[];
  /** 10.1: live grants from the permission matrix, per feature key with any access. */
  grants?: Record<string, { level: "view" | "operate" | "configure"; scope: string; mode: string }>;
  /** WP34: the company's money, date and identifier conventions, from its country. */
  locale?: CompanyLocale | null;
}

export interface CompanyLocale {
  country: string;
  currency: string;
  date_format: string;
  timezone: string;
  number_locale?: string | null;
  /** Package 23: first day of the week, ISO (Monday = 1), from `locale.week_start_day`. */
  week_start_day?: number;
  /** Package 23: `locale.currency_display`. */
  currency_display?: "symbol" | "code" | "name" | null;
  tax_id_label?: string | null;
  bank_identifier?: string | null;
  branch_code_label?: string | null;
}

interface TokenResponse {
  access_token: string;
  token_type: string;
}

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthContextValue {
  status: AuthStatus;
  user: CurrentUser | null;
  /** Resolves with a second step (1.11) when the account or the company needs one; the
   * session starts only after `establishSession` with the token that step gives. */
  login: (email: string, password: string, companyCode?: string) => Promise<MfaChallenge | null | void>;
  /** `POST /auth/activate` (route 11) already logs the caller in and
   * returns the same token shape login() does (Spec 10.2) — this adopts
   * an access token already obtained elsewhere instead of calling
   * `/auth/login` a second time. */
  establishSession: (accessToken: string) => Promise<void>;
  refreshMe?: () => Promise<CurrentUser | null>;
  logout: () => Promise<void>;
  /** True only when the API interceptor's refresh-and-retry both failed on
   * an already-in-flight request (a session that was good, then wasn't) —
   * never on the ordinary "never logged in yet" boot check. LoginPage reads
   * this to explain the redirect instead of showing a blank form with no
   * indication anything happened. */
  sessionExpired: boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

async function fetchMe(): Promise<CurrentUser> {
  const { data } = await apiClient.get<CurrentUser>("/auth/me");
  return data;
}

const LOGOUT_SIGNAL_KEY = "ems_logout_signal";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<CurrentUser | null>(null);
  // Dates follow the company's own format. Set during render (it is idempotent) so the first
  // screen drawn for this user already uses it (work prompt 34).
  setDateFormat(user?.locale?.date_format);
  const [sessionExpired, setSessionExpired] = useState(false);
  const queryClient = useQueryClient();

  const clearSession = useCallback(() => {
    setAccessToken(null);
    setUser(null);
    setStatus("unauthenticated");
  }, []);

  // After logout, other copies of the app must not keep showing data:
  // - a page the browser restores from its back/forward cache still holds its own
  //   in-memory token, so a restored page reloads and boots again (the revoked
  //   refresh cookie then sends it to /login);
  // - other open tabs hear the logout through localStorage and clear at once.
  useEffect(() => {
    function onPageShow(event: PageTransitionEvent) {
      if (event.persisted) window.location.reload();
    }
    function onStorage(event: StorageEvent) {
      if (event.key === LOGOUT_SIGNAL_KEY) {
        clearSession();
        queryClient.clear();
      }
    }
    window.addEventListener("pageshow", onPageShow);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener("pageshow", onPageShow);
      window.removeEventListener("storage", onStorage);
    };
  }, [clearSession, queryClient]);

  // The interceptor calls this when a refresh-and-retry both fail — the
  // session is over from an already-in-flight request, not just at boot,
  // which is the one case worth telling the user about on the way back to
  // the login page.
  useEffect(() => {
    setOnSessionExpired(() => {
      setSessionExpired(true);
      clearSession();
    });
  }, [clearSession]);

  useEffect(() => {
    // Spec 14.2: one refresh call on app load. Success means the httpOnly
    // cookie is still good; failure just means "show the login page," not
    // an error to surface anywhere.
    let cancelled = false;
    async function bootstrap() {
      try {
        const { data } = await apiClient.post<TokenResponse>("/auth/refresh");
        if (cancelled) return;
        setAccessToken(data.access_token);
        const me = await fetchMe();
        if (cancelled) return;
        setUser(me);
        setStatus("authenticated");
      } catch {
        if (cancelled) return;
        clearSession();
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [clearSession]);

  const establishSession = useCallback(async (accessToken: string) => {
    setAccessToken(accessToken);
    const me = await fetchMe();
    setUser(me);
    setStatus("authenticated");
    setSessionExpired(false);
  }, []);

  const refreshMe = useCallback(async () => {
    try {
      const me = await fetchMe();
      setUser(me);
      return me;
    } catch {
      return null;
    }
  }, []);

  const login = useCallback(
    async (email: string, password: string, companyCode?: string) => {
      const { data } = await apiClient.post<LoginResult>("/auth/login", {
        email,
        password,
        company_code: companyCode || undefined,
      });
      const challenge = challengeFrom(data);
      if (challenge || !data.access_token) return challenge;
      await establishSession(data.access_token);
      return null;
    },
    [establishSession],
  );

  const logout = useCallback(async () => {
    try {
      await apiClient.post("/auth/logout");
    } finally {
      clearSession();
      // Drop every cached API response, so nothing from this session can be
      // shown again by the browser Back button or the next user of this tab.
      queryClient.clear();
      try {
        localStorage.setItem(LOGOUT_SIGNAL_KEY, String(Date.now()));
      } catch {
        // storage unavailable: this tab is still logged out
      }
    }
  }, [clearSession, queryClient]);

  const value = useMemo<AuthContextValue>(
    () => ({ status, user, login, establishSession, refreshMe, logout, sessionExpired }),
    [status, user, login, establishSession, refreshMe, logout, sessionExpired],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
