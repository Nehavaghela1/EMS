import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ProbationHistoryCard } from "../components/ProbationHistoryCard";
import { ProfileSectionsTab } from "../components/ProfileSectionsTab";
import { MyContactsCard } from "../components/MyContactsCard";
import { AssetEditDrawer } from "../components/AssetEditDrawer";
import { ResignationQueuePage } from "../pages/ResignationQueuePage";
import { FieldSectionsEditor } from "../../settings/components/FieldSectionsEditor";
import * as hr from "../api";
import * as assetApi from "../assetApi";
import * as AuthContextModule from "../../../app/auth-context";

// Package 25 phase 3, hr (finding 23): probation decision, profile sections, my contacts,
// the resignation queue, asset edit and the field sections editor.

function wrap(ui: ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const PAST = "2020-01-31";
const FUTURE = "2999-12-31";

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("Probation decision", () => {
  beforeEach(() => {
    vi.spyOn(hr, "getProbationHistory").mockResolvedValue([]);
  });

  it("HR records a confirmation once the probation has ended", async () => {
    const user = userEvent.setup();
    const decide = vi.spyOn(hr, "decideProbation").mockResolvedValue({
      id: "d1", employee_id: "e1", outcome: "confirmed", previous_end_date: PAST, new_end_date: null,
      reason: null, decided_by: "u1", decided_at: "2026-01-01T00:00:00Z",
    });
    const onDecided = vi.fn();
    render(<ProbationHistoryCard employeeId="e1" probationEndDate={PAST} probationStatus="pending" canDecide onDecided={onDecided} />);

    await user.click(await screen.findByRole("button", { name: "Record decision" }));
    expect(decide).toHaveBeenCalledWith("e1", { outcome: "confirmed" });
    await waitFor(() => expect(onDecided).toHaveBeenCalled());
    expect(await screen.findByRole("table", { name: "Probation decisions" })).toBeInTheDocument();
  });

  it("asks for a date and a reason before extending", async () => {
    const user = userEvent.setup();
    const decide = vi.spyOn(hr, "decideProbation");
    render(<ProbationHistoryCard employeeId="e1" probationEndDate={PAST} probationStatus="pending" canDecide />);

    await user.selectOptions(await screen.findByLabelText("Decision"), "extended");
    await user.click(screen.getByRole("button", { name: "Record decision" }));
    expect(decide).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(/new end date and a reason/i);
  });

  it("offers no form before the end date, and none without the grant", async () => {
    const { unmount } = render(
      <ProbationHistoryCard employeeId="e1" probationEndDate={FUTURE} probationStatus="pending" canDecide />,
    );
    expect(await screen.findByText(/once the probation ends/i)).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Probation decision" })).not.toBeInTheDocument();
    unmount();

    render(<ProbationHistoryCard employeeId="e1" probationEndDate={PAST} probationStatus="pending" />);
    await screen.findByText("No decisions yet.");
    expect(screen.queryByRole("button", { name: "Record decision" })).not.toBeInTheDocument();
  });
});

describe("Skills & background", () => {
  it("lists, adds a skill, and shows a designed empty state", async () => {
    const user = userEvent.setup();
    vi.spyOn(hr, "listSectionEntries").mockImplementation(async (_e, section) =>
      section === "skills" ? [{ id: "s1", name: "Python", level: "advanced", years_experience: 4 }] : [],
    );
    const create = vi.spyOn(hr, "createSectionEntry").mockResolvedValue({ id: "s2", name: "SQL", level: "beginner", years_experience: null });
    render(<ProfileSectionsTab employeeId="e1" sections={["skills", "education"]} canEdit canVerify={false} />);

    expect(await screen.findByText(/Python · Advanced · 4 yrs/)).toBeInTheDocument();
    expect(await screen.findByText(/No education added yet. Use Add to record one./)).toBeInTheDocument();

    const skills = screen.getByRole("region", { name: "Skills" });
    await user.click(within(skills).getByRole("button", { name: "Add" }));
    await user.type(within(skills).getByLabelText("Skill"), "SQL");
    await user.click(within(skills).getByRole("button", { name: "Save" }));
    expect(create).toHaveBeenCalledWith("e1", "skills", { name: "SQL", level: "beginner", years_experience: null });
    expect(await within(skills).findByText(/SQL · Beginner/)).toBeInTheDocument();
  });

  it("read-only for a manager: no Add, Edit or Delete", async () => {
    vi.spyOn(hr, "listSectionEntries").mockResolvedValue([{ id: "s1", name: "Python", level: "expert", years_experience: null }]);
    render(<ProfileSectionsTab employeeId="e1" sections={["skills"]} canEdit={false} canVerify={false} />);
    await screen.findByText(/Python · Expert/);
    expect(screen.queryByRole("button", { name: "Add" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Use Add/)).not.toBeInTheDocument();
  });

  it("HR verifies an education entry", async () => {
    const user = userEvent.setup();
    vi.spyOn(hr, "listSectionEntries").mockResolvedValue([
      { id: "ed1", institution: "IIT", degree: "BTech", start_date: "2010-07-01", end_date: "2014-05-31", verification_status: "unverified" },
    ]);
    const verify = vi.spyOn(hr, "setSectionVerified").mockResolvedValue({
      id: "ed1", institution: "IIT", degree: "BTech", start_date: "2010-07-01", end_date: "2014-05-31", verification_status: "verified",
    });
    render(<ProfileSectionsTab employeeId="e1" sections={["education"]} canEdit={false} canVerify />);
    await user.click(await screen.findByRole("button", { name: "Verify" }));
    expect(verify).toHaveBeenCalledWith("e1", "education", "ed1", true);
    expect(await screen.findByText("Verified")).toBeInTheDocument();
  });
});

describe("My contact details", () => {
  const base: hr.MyContacts = {
    emails: [{ id: "c1", kind: "email", value: "me@home.test", label: "personal", is_primary: true, verified_at: null }],
    phones: [],
    self_edit_contacts: "direct",
    max_personal_emails: 2,
    max_phones: 1,
  };

  it("adds an email, then verifies it with the emailed code", async () => {
    const user = userEvent.setup();
    vi.spyOn(hr, "getMyContacts").mockResolvedValue(base);
    const add = vi.spyOn(hr, "addMyEmail").mockResolvedValue(base.emails[0]);
    const verify = vi.spyOn(hr, "verifyMyEmail").mockResolvedValue({ ...base.emails[0], verified_at: "2026-01-01T00:00:00Z" });
    render(<MyContactsCard />);

    await user.click(await screen.findByRole("button", { name: "Add personal email" }));
    await user.type(screen.getByLabelText("Personal email"), "second@home.test");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(add).toHaveBeenCalledWith("second@home.test", "personal");
    expect(await screen.findByText(/We sent a code/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Code for me@home.test"), "123456");
    await user.click(screen.getByRole("button", { name: "Verify" }));
    expect(verify).toHaveBeenCalledWith("c1", "123456");
  });

  it("stays readable when the company turns editing off", async () => {
    vi.spyOn(hr, "getMyContacts").mockResolvedValue({ ...base, self_edit_contacts: "off" });
    render(<MyContactsCard />);
    expect(await screen.findByText(/does not let employees edit/)).toBeInTheDocument();
    expect(screen.getByText("me@home.test")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });
});

describe("Resignation queue", () => {
  beforeEach(() => {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u1", role: "hr_admin", grants: {} } as unknown as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
  });

  it("shows waiting ones first, decided ones on request, and links to the exit tab", async () => {
    const user = userEvent.setup();
    vi.spyOn(hr, "listResignations").mockResolvedValue([
      { id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "E1", resignation_status: "submitted", resignation_date: "2026-11-01", last_working_date: "2026-12-31" },
      { id: "e2", first_name: "Ravi", last_name: "Shah", employee_code: "E2", resignation_status: "approved", resignation_date: "2026-10-01", last_working_date: "2026-11-30" },
    ] as unknown as hr.Employee[]);
    wrap(<ResignationQueuePage />);

    const link = await screen.findByRole("link", { name: "Asha Rao" });
    expect(link).toHaveAttribute("href", "/employees/e1?tab=exit");
    expect(screen.queryByText("Ravi Shah")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("Show decided"));
    expect(await screen.findByRole("link", { name: "Ravi Shah" })).toBeInTheDocument();
  });

  it("explains an empty queue", async () => {
    vi.spyOn(hr, "listResignations").mockResolvedValue([]);
    wrap(<ResignationQueuePage />);
    expect(await screen.findByText(/No resignation is waiting for a decision/)).toBeInTheDocument();
  });
});

describe("Asset edit", () => {
  const asset = {
    id: "a1", company_id: "c1", asset_code: "LAP-1", name: "MacBook", category: "Laptops",
    purchase_date: "2024-01-01", purchase_amount: "50000.00", warranty_expiry: null, condition: "good",
    status: "available", location_id: null, notes: null, created_at: "2024-01-01T00:00:00Z",
    open_assignment: null, category_id: "k1", category_name: "Laptops", valuation: null,
  } as assetApi.AssetWithValue;

  it("retires an asset, sending only the status", async () => {
    const user = userEvent.setup();
    const update = vi.spyOn(assetApi, "updateAsset").mockResolvedValue(asset);
    const onSaved = vi.fn();
    render(<AssetEditDrawer asset={asset} onClose={vi.fn()} onSaved={onSaved} />);
    expect(screen.queryByRole("option", { name: "Assigned" })).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Status"), "retired");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(update).toHaveBeenCalledWith("a1", { status: "retired" });
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it("locks the status of an asset someone holds", () => {
    render(<AssetEditDrawer asset={{ ...asset, status: "assigned" }} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect(screen.getByLabelText("Status")).toBeDisabled();
    expect(screen.getByText(/Return it before changing its status/)).toBeInTheDocument();
  });
});

describe("Field sections editor", () => {
  it("renames one, adds one and saves them together", async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(hr, "writeFieldSections").mockResolvedValue({ sections: [], fields: [], custom_field_limit: 20 });
    const onSaved = vi.fn();
    render(
      <FieldSectionsEditor
        sections={[{ key: "basic", name: "Basic", display_order: 0 }, { key: "work", name: "Work", display_order: 1 }]}
        onSaved={onSaved}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Edit sections" }));
    const first = screen.getByLabelText("Section 1 name");
    await user.clear(first);
    await user.type(first, "Basics");
    await user.click(screen.getByRole("button", { name: "Add section" }));
    await user.type(screen.getByLabelText("Section 3 name"), "Bank");
    await user.click(screen.getByRole("button", { name: "Save sections" }));
    expect(write).toHaveBeenCalledWith([
      { key: "basic", name: "Basics" },
      { key: "work", name: "Work" },
      { name: "Bank" },
    ]);
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });
});
