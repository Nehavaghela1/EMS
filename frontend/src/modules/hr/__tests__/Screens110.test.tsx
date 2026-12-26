import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, type AxiosResponse } from "axios";
import { OrgChartPage } from "../pages/OrgChartPage";
import { EmployeeDocumentsCard } from "../components/EmployeeDocumentsCard";
import { ProbationHistoryCard } from "../components/ProbationHistoryCard";
import { SessionsCard } from "../../identity/components/SessionsCard";
import * as hr from "../api";
import * as platform from "../../platform/api";
import * as sessions from "../../identity/sessions";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 1.10: org chart, employee documents, probation history, sessions. */

function apiError(status: number, message: string) {
  const response = {
    status,
    data: { error: { code: "x", message, details: null, request_id: "r" } },
  } as AxiosResponse;
  return new AxiosError("Request failed", "ERR_BAD_REQUEST", undefined, undefined, response);
}

const PEOPLE: hr.OrgChartPerson[] = [
  { id: "ceo", name: "Asha Rao", position: "CEO", department: null, reporting_manager_id: null },
  { id: "cto", name: "Vik Shah", position: "CTO", department: "Tech", reporting_manager_id: "ceo" },
  { id: "dev", name: "Meera Iyer", position: "Developer", department: "Tech", reporting_manager_id: "cto" },
  { id: "cfo", name: "Ravi Nair", position: "CFO", department: "Finance", reporting_manager_id: "ceo" },
  { id: "acct", name: "Lata Pillai", position: "Accountant", department: "Finance", reporting_manager_id: "cfo" },
];

describe("1.10 Org chart", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(hr, "getOrgChart").mockResolvedValue(PEOPLE);
  });

  it("nests people under their managers", async () => {
    render(<MemoryRouter><OrgChartPage /></MemoryRouter>);
    const chart = await screen.findByRole("list", { name: "Org chart" });
    const top = within(chart).getAllByRole("listitem")[0];
    expect(within(top).getByText("Asha Rao")).toBeInTheDocument();
    expect(within(top).getByText("CEO · 2 direct reports")).toBeInTheDocument();
    expect(within(top).getByText("Vik Shah")).toBeInTheDocument();
    expect(within(top).getByText("Meera Iyer")).toBeInTheDocument();
  });

  it("a search keeps the match and the chain above it only", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><OrgChartPage /></MemoryRouter>);
    await screen.findByText("Asha Rao");
    await user.type(screen.getByLabelText("Find a person"), "accountant");
    expect(screen.getByText("Lata Pillai")).toBeInTheDocument();
    expect(screen.getByText("Ravi Nair")).toBeInTheDocument();
    expect(screen.getByText("Asha Rao")).toBeInTheDocument();
    expect(screen.queryByText("Vik Shah")).not.toBeInTheDocument();
    expect(screen.queryByText("Meera Iyer")).not.toBeInTheDocument();
  });
});

const DOC: platform.EmployeeDocument = {
  id: "d1",
  company_id: "c",
  employee_id: "e1",
  file_object_id: "f",
  document_type: "id_proof",
  name: "Passport scan",
  created_at: "2026-12-01T00:00:00Z",
};

describe("1.10 Employee documents (2.5 gaps)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("lists, uploads with type and name, and downloads", async () => {
    const user = userEvent.setup();
    vi.spyOn(platform, "fetchEmployeeDocuments").mockResolvedValue([DOC]);
    const upload = vi
      .spyOn(platform, "uploadEmployeeDocument")
      .mockResolvedValue({ ...DOC, id: "d2", name: "Offer", document_type: "offer_letter" });
    const download = vi.spyOn(platform, "downloadEmployeeDocument").mockResolvedValue(undefined);
    render(<EmployeeDocumentsCard employeeId="e1" canManage={false} />);

    expect(await screen.findByText("Passport scan")).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Documents" })).getByText("ID proof")).toBeInTheDocument();
    expect(screen.getByText("PDF, JPG, PNG or DOCX, up to 25 MB")).toBeInTheDocument();
    expect(screen.getByLabelText("File")).toHaveAttribute("accept", ".pdf,.jpg,.jpeg,.png,.docx");
    expect(screen.queryByRole("button", { name: "Delete Passport scan" })).not.toBeInTheDocument();

    const file = new File(["x"], "offer.pdf", { type: "application/pdf" });
    await user.upload(screen.getByLabelText("File"), file);
    await user.selectOptions(screen.getByLabelText("Type"), "offer_letter");
    await user.type(screen.getByLabelText("Name"), "  Offer ");
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(upload).toHaveBeenCalledWith("e1", { file, document_type: "offer_letter", name: "Offer" });
    expect(await screen.findByText("Offer")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Download Passport scan" }));
    expect(download).toHaveBeenCalledWith("e1", "d1", "Passport scan");
  });

  it("shows the server's message for a wrong type or a file too large", async () => {
    const user = userEvent.setup();
    vi.spyOn(platform, "fetchEmployeeDocuments").mockResolvedValue([]);
    vi.spyOn(platform, "uploadEmployeeDocument")
      .mockRejectedValueOnce(apiError(413, "File size exceeds maximum upload limit of 25 MB."))
      .mockRejectedValueOnce(apiError(422, "File type not allowed."));
    render(<EmployeeDocumentsCard employeeId="e1" canManage />);
    expect(await screen.findByText("No documents yet.")).toBeInTheDocument();
    await user.upload(screen.getByLabelText("File"), new File(["x"], "big.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByText("File size exceeds maximum upload limit of 25 MB.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByText("File type not allowed.")).toBeInTheDocument();
  });

  it("HR can delete a document", async () => {
    const user = userEvent.setup();
    vi.spyOn(platform, "fetchEmployeeDocuments").mockResolvedValue([DOC]);
    const del = vi.spyOn(platform, "deleteEmployeeDocument").mockResolvedValue(undefined);
    render(<EmployeeDocumentsCard employeeId="e1" canManage />);
    await user.click(await screen.findByRole("button", { name: "Delete Passport scan" }));
    expect(del).toHaveBeenCalledWith("e1", "d1");
    expect(await screen.findByText("No documents yet.")).toBeInTheDocument();
  });
});

describe("1.10 Probation history", () => {
  it("lists every decision with outcome, dates and reason", async () => {
    vi.restoreAllMocks();
    const get = vi.spyOn(hr, "getProbationHistory").mockResolvedValue([
      {
        id: "p2",
        employee_id: "e1",
        outcome: "confirmed",
        previous_end_date: "2026-09-30",
        new_end_date: null,
        reason: null,
        decided_by: "u",
        decided_at: "2026-10-01T00:00:00Z",
      },
      {
        id: "p1",
        employee_id: "e1",
        outcome: "extended",
        previous_end_date: "2026-06-30",
        new_end_date: "2026-09-30",
        reason: "Needs more time on the payroll module",
        decided_by: "u",
        decided_at: "2026-06-25T00:00:00Z",
      },
    ]);
    render(<ProbationHistoryCard employeeId="e1" probationEndDate="2026-09-30" probationStatus="confirmed" />);
    const table = await screen.findByRole("table", { name: "Probation decisions" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]).getByText("Confirmed")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Extended")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Needs more time on the payroll module")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("e1");
  });
});

describe("1.10 Sessions", () => {
  it("lists devices, marks this one, and signs another out", async () => {
    vi.restoreAllMocks();
    const user = userEvent.setup();
    vi.spyOn(sessions, "listSessions").mockResolvedValue([
      { id: "s1", device_info: "Chrome on Mac", ip_address: null, signed_in_at: "2026-12-10T10:00:00Z", expires_at: "2026-12-17T10:00:00Z", current: true },
      { id: "s2", device_info: "Safari on iPhone", ip_address: "10.0.0.2", signed_in_at: "2026-12-09T10:00:00Z", expires_at: "2026-12-16T10:00:00Z", current: false },
    ]);
    const signOut = vi.spyOn(sessions, "signOutSession").mockResolvedValue(undefined);
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: null,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    render(<SessionsCard />);
    const table = await screen.findByRole("table", { name: "Sessions" });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]).getByText("(this device)")).toBeInTheDocument();
    expect(within(rows[1]).queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
    await user.click(within(rows[2]).getByRole("button", { name: "Sign out" }));
    expect(signOut).toHaveBeenCalledWith("s2");
    expect(screen.queryByText("Safari on iPhone")).not.toBeInTheDocument();
  });
});
