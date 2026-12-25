import type { ReactNode } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import type {
  Candidate,
  CandidateDetail,
  InviteBatchResult,
  InviteRowResult,
  InviteTemplateList,
  JoinView,
  OnboardingConfig,
} from "../api";
import { CandidatesPage } from "../pages/CandidatesPage";
import { CandidateRecordPage } from "../pages/CandidateRecordPage";
import { JoinPage } from "../pages/JoinPage";

/**
 * Package 21 frontend: the candidate list, the invite flow, the candidate record and
 * the public join page. Only the network is mocked (the axios adapter); the pages, the
 * shared list header, the bulk bar and the tables are the real ones.
 */

function candidate(n: number, over: Partial<Candidate> = {}): Candidate {
  return {
    id: `cand-${n}`,
    first_name: `Person${n}`,
    last_name: "Rao",
    full_name: `Person${n} Rao`,
    email: `p${n}@mail.test`,
    work_email: null,
    phone: null,
    position: "Analyst",
    department_id: null,
    department_name: "Finance",
    location_id: null,
    location_name: null,
    designation_id: null,
    employment_type: "full_time",
    reporting_manager_id: null,
    reporting_manager_name: null,
    buddy_employee_id: null,
    buddy_name: null,
    joining_date: "2027-02-01",
    status: "draft",
    withdrawn_reason: null,
    invite_count: 0,
    last_invited_at: null,
    scheduled_invite_on: null,
    invite_link_expires_at: null,
    details_submitted_at: null,
    employee_id: null,
    converted_at: null,
    documents_verified: 0,
    documents_mandatory: 2,
    tasks_open: 1,
    created_at: "2026-12-01T00:00:00Z",
    ...over,
  };
}

const ALL = Array.from({ length: 500 }, (_, i) => candidate(i + 1));
/** The five the search "batch7" finds on the server: a subset of the 500. */
const FILTERED = ALL.slice(10, 15);

const CONFIG: OnboardingConfig = {
  default_invite_timing: "now",
  buddy_rule: "none",
  document_verifier: "hr",
  document_types: {},
  max_invite_batch: 500,
};

const TEMPLATES: InviteTemplateList = { fields: [], builtin_subject: "Welcome", builtin_body: "Hi", templates: [] };

interface Seen {
  method: string;
  url: string;
  params: Record<string, unknown>;
  body: unknown;
}

let seen: Seen[] = [];
let handler: (s: Seen) => { status: number; data: unknown } | undefined = () => undefined;

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  const body = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
  const s: Seen = { method, url, params: (config.params ?? {}) as Record<string, unknown>, body };
  seen.push(s);
  const custom = handler(s);
  let reply: { status: number; data: unknown } | undefined = custom;
  if (!reply && method === "get") {
    if (url === "/saved-views") reply = { status: 200, data: [] };
    else if (url === "/departments") reply = { status: 200, data: { items: [], page: 1, limit: 100, total: 0, pages: 1, has_next: false } };
    else if (url === "/onboarding/config") reply = { status: 200, data: CONFIG };
    else if (url === "/onboarding/invite-templates") reply = { status: 200, data: TEMPLATES };
    else if (url === "/onboarding/candidates") reply = { status: 200, data: s.params.q ? FILTERED : ALL };
  }
  if (reply && reply.status < 400) {
    return Promise.resolve({ data: reply.data, status: reply.status, statusText: "OK", headers: {}, config });
  }
  const response = {
    data: reply?.data ?? { detail: "Not found" },
    status: reply?.status ?? 404,
    statusText: "Error",
    headers: {},
    config,
  };
  return Promise.reject(new AxiosError("Request failed", "ERR_BAD_REQUEST", config, null, response));
}

function signIn(role: AuthContextModule.UserRole = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "hr@acme.test",
      role,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: defaultGrants(role),
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderAt(path: string, node: ReactNode, pattern = path) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path={pattern} element={node} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function rowResult(c: Candidate, outcome: InviteRowResult["outcome"], reason: string | null = null): InviteRowResult {
  return {
    candidate_id: c.id,
    candidate_name: c.full_name,
    outcome,
    reason,
    invite_count: outcome === "sent" ? 1 : c.invite_count,
    last_invited_at: outcome === "sent" ? "2026-12-25T10:00:00Z" : null,
    scheduled_for: null,
  };
}

function invitePosts(): Seen[] {
  return seen.filter((s) => s.method === "post" && s.url === "/onboarding/invites");
}

const original = apiClient.defaults.adapter;

beforeEach(() => {
  vi.restoreAllMocks();
  seen = [];
  handler = () => undefined;
  apiClient.defaults.adapter = adapter;
  signIn();
});

afterEach(() => {
  apiClient.defaults.adapter = original;
  window.location.hash = "";
});

// 500 rows on a slow CI runner: more than vitest's default 5 s per test.
describe("O10: select-all respects the current filter", { timeout: 30_000 }, () => {
  it("500 candidates, search to 5, select all, Invite: the confirmation says 5 and exactly those 5 are sent", async () => {
    const user = userEvent.setup();
    handler = (s) =>
      s.method === "post" && s.url === "/onboarding/invites"
        ? {
            status: 200,
            data: {
              requested: 5,
              sent: 5,
              scheduled: 0,
              failed: 0,
              skipped: 0,
              results: FILTERED.map((c) => rowResult(c, "sent")),
            } satisfies InviteBatchResult,
          }
        : undefined;
    renderAt("/employees/onboarding", <CandidatesPage />);

    // 500 rows: a slow CI runner needs more than the default 1 s to draw them.
    await screen.findByText("Person500 Rao", undefined, { timeout: 10_000 });
    expect(screen.getAllByRole("checkbox", { name: /^Select Person/ })).toHaveLength(500);

    await user.type(screen.getByRole("searchbox", { name: "Search candidates" }), "batch7");
    await waitFor(() => expect(screen.getAllByRole("checkbox", { name: /^Select Person/ })).toHaveLength(5), {
      timeout: 10_000,
    });
    const searched = seen.filter((s) => s.url === "/onboarding/candidates" && s.params.q === "batch7");
    expect(searched.length).toBeGreaterThan(0);

    await user.click(screen.getByRole("checkbox", { name: "Select all shown rows" }));
    const bar = screen.getByRole("region", { name: "Bulk actions" });
    expect(within(bar).getByRole("status")).toHaveTextContent("5 candidates selected");

    await user.click(within(bar).getByRole("button", { name: "Invite" }));
    const confirm = await screen.findByRole("dialog");
    expect(confirm).toHaveTextContent("Invite 5 candidates?");
    expect(confirm).not.toHaveTextContent("500");
    await user.click(within(confirm).getByRole("button", { name: "Invite (5)" }));

    const drawer = await screen.findByRole("dialog", { name: "Invite 5 candidates" });
    await user.click(within(drawer).getByRole("button", { name: "Send to 5 candidates" }));

    await waitFor(() => expect(invitePosts()).toHaveLength(1));
    const body = invitePosts()[0].body as { candidate_ids: string[]; timing: string };
    expect(body.candidate_ids).toEqual(FILTERED.map((c) => c.id));
    expect(body.timing).toBe("now");

    const panel = await screen.findByRole("region", { name: "Invite results" });
    expect(panel).toHaveTextContent("Of 5 requested: 5 sent, 0 scheduled, 0 failed, 0 skipped.");
    expect(within(panel).getAllByText("Sent")).toHaveLength(5);
  });

  it("rows selected before the search narrows the list are not sent: the count follows the filter", async () => {
    const user = userEvent.setup();
    renderAt("/employees/onboarding", <CandidatesPage />);
    // 500 rows: a slow CI runner needs more than the default 1 s to draw them.
    await screen.findByText("Person500 Rao", undefined, { timeout: 10_000 });

    await user.click(screen.getByRole("checkbox", { name: "Select all shown rows" }));
    expect(within(screen.getByRole("region", { name: "Bulk actions" })).getByRole("status")).toHaveTextContent(
      "500 candidates selected",
    );

    await user.type(screen.getByRole("searchbox", { name: "Search candidates" }), "batch7");
    await waitFor(() => expect(screen.getAllByRole("checkbox", { name: /^Select Person/ })).toHaveLength(5), {
      timeout: 10_000,
    });
    const bar = screen.getByRole("region", { name: "Bulk actions" });
    expect(within(bar).getByRole("status")).toHaveTextContent("5 candidates selected");

    await user.click(within(bar).getByRole("button", { name: "Invite" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Invite 5 candidates?");
  });
});

describe("O12: per-row outcome, not one toast", () => {
  it("a mixed result shows each candidate's own outcome and reason, and reads as a partial failure", async () => {
    const user = userEvent.setup();
    const [a, b, c] = FILTERED;
    handler = (s) =>
      s.method === "post" && s.url === "/onboarding/invites"
        ? {
            status: 200,
            data: {
              requested: 3,
              sent: 1,
              scheduled: 0,
              failed: 1,
              skipped: 1,
              results: [
                rowResult(a, "sent"),
                rowResult(b, "failed", "The mail server refused the address."),
                rowResult(c, "skipped", "Already converted to an employee."),
              ],
            } satisfies InviteBatchResult,
          }
        : undefined;
    renderAt("/employees/onboarding", <CandidatesPage />);
    // 500 rows: a slow CI runner needs more than the default 1 s to draw them.
    await screen.findByText("Person500 Rao", undefined, { timeout: 10_000 });

    for (const row of [a, b, c]) await user.click(screen.getByRole("checkbox", { name: `Select ${row.full_name}` }));
    const bar = screen.getByRole("region", { name: "Bulk actions" });
    await user.click(within(bar).getByRole("button", { name: "Invite" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Invite (3)" }));
    const drawer = await screen.findByRole("dialog", { name: "Invite 3 candidates" });
    await user.click(within(drawer).getByRole("button", { name: "Send to 3 candidates" }));

    const panel = await screen.findByRole("region", { name: "Invite results" });
    expect(within(panel).getByRole("heading", { name: "Some invites did not go" })).toBeInTheDocument();
    expect(panel).toHaveTextContent("Of 3 requested: 1 sent, 0 scheduled, 1 failed, 1 skipped.");
    const rows = within(panel).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringContaining(`${a.full_name}Sent`),
      expect.stringContaining(`${b.full_name}FailedThe mail server refused the address.`),
      expect.stringContaining(`${c.full_name}SkippedAlready converted to an employee.`),
    ]);
    expect((invitePosts()[0].body as { candidate_ids: string[] }).candidate_ids).toEqual([a.id, b.id, c.id]);
  });

  it("a manager sees their team's candidates without selection, invite or New candidate (Rule 14)", async () => {
    signIn("manager");
    renderAt("/employees/onboarding", <CandidatesPage />);
    // 500 rows: a slow CI runner needs more than the default 1 s to draw them.
    await screen.findByText("Person500 Rao", undefined, { timeout: 10_000 });
    expect(screen.queryByRole("checkbox", { name: /^Select Person/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New candidate" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Joining my team" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Invites" })).not.toBeInTheDocument();
  });
});

function detail(over: Partial<CandidateDetail> = {}): CandidateDetail {
  return {
    ...candidate(1, { status: "documents_verified", invite_count: 2, last_invited_at: "2026-12-20T09:30:00Z" }),
    details: {},
    detail_fields: {},
    documents: [],
    tasks: [],
    invites: [],
    conversion: { allowed: true, opens_on: null, blockers: [], warnings: ["Tasks that block conversion are still open: Laptop."] },
    can_edit: true,
    can_invite: true,
    can_verify_documents: true,
    ...over,
  };
}

describe("Candidate record: convert with warnings", () => {
  it("a 409 asking for confirmation shows the warnings, and Convert anyway re-posts with confirm_warnings", async () => {
    const user = userEvent.setup();
    const warning = "Tasks that block conversion are still open: Laptop.";
    handler = (s) => {
      if (s.method === "get" && s.url === "/onboarding/candidates/cand-1") return { status: 200, data: detail() };
      if (s.method === "post" && s.url === "/onboarding/candidates/cand-1/convert") {
        const confirmed = (s.body as { confirm_warnings: boolean }).confirm_warnings;
        return confirmed
          ? {
              status: 200,
              data: { candidate_id: "cand-1", employee_id: "emp-9", employee_code: "E-100", activation_sent_to: "p1@mail.test" },
            }
          : {
              status: 409,
              data: {
                error: {
                  code: "conflict",
                  message: `Confirm to convert anyway: ${warning}`,
                  details: { warnings: [warning], confirmation_required: true },
                  request_id: "r1",
                },
              },
            };
      }
      return undefined;
    };
    renderAt("/employees/onboarding/cand-1", <CandidateRecordPage />, "/employees/onboarding/:id");

    await user.click(await screen.findByRole("button", { name: "Convert to employee" }));
    const confirm = await screen.findByRole("alertdialog", { name: "Confirm conversion" });
    expect(confirm).toHaveTextContent(warning);
    await user.click(within(confirm).getByRole("button", { name: "Convert anyway" }));

    expect(await screen.findByText(/Converted: employee E-100/)).toBeInTheDocument();
    const posts = seen.filter((s) => s.method === "post" && s.url.endsWith("/convert")).map((s) => s.body);
    expect(posts).toEqual([{ confirm_warnings: false }, { confirm_warnings: true }]);
  });

  it("shows the server's invite count and blockers, and no Convert button while conversion is not allowed", async () => {
    handler = (s) =>
      s.method === "get" && s.url === "/onboarding/candidates/cand-1"
        ? {
            status: 200,
            data: detail({
              conversion: { allowed: false, opens_on: "2027-01-25", blockers: ["Mandatory documents not verified: PAN."], warnings: [] },
            }),
          }
        : undefined;
    renderAt("/employees/onboarding/cand-1", <CandidateRecordPage />, "/employees/onboarding/:id");

    expect(await screen.findByText("Mandatory documents not verified: PAN.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Convert to employee" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Re-invite" })).toBeInTheDocument();
    const invites = screen.getByRole("heading", { name: "Invites" }).closest("section") as HTMLElement;
    expect(within(invites).getByText("Times invited").nextElementSibling).toHaveTextContent("2");
  });
});

const JOIN: JoinView = {
  first_name: "Asha",
  company_name: "Acme",
  joining_date: "2027-02-01",
  position: "Analyst",
  status: "invited",
  phone: null,
  details: {},
  detail_fields: { emergency_contact_name: "Emergency contact name" },
  required_details: ["emergency_contact_name"],
  documents: [
    { id: "doc-1", document_type: "pan", label: "PAN card", is_mandatory: true, status: "required", rejection_reason: null },
  ],
  can_submit: true,
};

describe("Public join page", () => {
  it("reads the secret from the address fragment and sends it only in the request body", async () => {
    const user = userEvent.setup();
    const secret = "s3cret-token-from-the-email-123";
    window.location.hash = `#${secret}`;
    handler = (s) => (s.method === "post" && s.url.startsWith("/onboarding/join/") ? { status: 200, data: JOIN } : undefined);
    renderAt("/join", <JoinPage />);

    expect(await screen.findByRole("heading", { name: "Welcome, Asha" })).toBeInTheDocument();
    const view = seen.find((s) => s.url === "/onboarding/join/view");
    expect(view?.body).toEqual({ token: secret });
    expect(view?.url).not.toContain(secret);
    expect(view?.params).toEqual({});

    await user.type(screen.getByLabelText("Emergency contact name *"), "Ravi Rao");
    await user.click(screen.getByRole("button", { name: "Save my details" }));
    await waitFor(() => expect(seen.some((s) => s.url === "/onboarding/join/details")).toBe(true));
    const details = seen.find((s) => s.url === "/onboarding/join/details");
    expect(details?.body).toEqual({ token: secret, phone: null, details: { emergency_contact_name: "Ravi Rao" } });

    await user.upload(screen.getByLabelText("Upload PAN card"), new File(["x"], "pan.pdf", { type: "application/pdf" }));
    await waitFor(() => expect(seen.some((s) => s.url === "/onboarding/join/upload")).toBe(true));
    const form = seen.find((s) => s.url === "/onboarding/join/upload")?.body as FormData;
    expect(form.get("token")).toBe(secret);
    expect(form.get("document_id")).toBe("doc-1");
    for (const s of seen) expect(s.url).not.toContain(secret);
  });

  it("an unknown or replaced link shows a plain 'not valid' message", async () => {
    window.location.hash = "#an-old-replaced-token-0001";
    renderAt("/join", <JoinPage />);
    expect(await screen.findByRole("heading", { name: "This link is not valid" })).toBeInTheDocument();
  });
});
