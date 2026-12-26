import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { RateChangesPage } from "../pages/RateChangesPage";
import * as platformApi from "../api";
import type { RateDraftDetail, RateDraftListItem, RateSource } from "../api";

// Package 25 phase 3, platform Table 1: the statutory rate-change review (super admin).
// Only the network is mocked; the order of the steps is enforced by the backend tests.

const ITEM: RateDraftListItem = {
  id: "d1",
  source_id: "s1",
  country: "IN",
  state: "MH",
  kind: "pt_slabs",
  status: "pending",
  effective_from: null,
  reason: "The Maharashtra PT page changed",
  created_at: "2026-12-20T00:00:00Z",
};

function detail(over: Partial<RateDraftDetail> = {}): RateDraftDetail {
  return {
    ...ITEM,
    proposed: null,
    fetched_sources: [],
    created_by: null,
    verified_by: null,
    verified_at: null,
    sources_checked: null,
    approved_by: null,
    approved_at: null,
    decision_note: null,
    current: { statutory_rates: [], pt_slabs: [{ min: "0" }], tax_slabs: [] },
    sources: [{ title: "MH PT", url: "https://mahagst.gov.in/pt" }],
    ...over,
  };
}

const page = <T,>(items: T[]) => ({ items, total: items.length, page: 1, limit: 100, pages: 1, has_next: false });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(platformApi, "listRateDrafts").mockResolvedValue(page([ITEM]));
});

async function openDraft(user: ReturnType<typeof userEvent.setup>) {
  const table = await screen.findByRole("table", { name: "Rate drafts" });
  await user.click(within(table).getByRole("button", { name: "Open" }));
  return screen.findByRole("dialog");
}

describe("Rate drafts", () => {
  it("fills in the numbers, then verifies with the official links checked", async () => {
    vi.spyOn(platformApi, "getRateDraft").mockResolvedValue(detail());
    const save = vi.spyOn(platformApi, "updateRateDraft").mockResolvedValue(detail({ proposed: { country: "IN" } }));
    const verify = vi.spyOn(platformApi, "verifyRateDraft").mockResolvedValue(detail({ status: "verified" }));
    const user = userEvent.setup();
    render(<RateChangesPage />);
    const drawer = await openDraft(user);
    expect(await within(drawer).findByLabelText("Rates in force today")).toBeInTheDocument();
    expect(within(drawer).getByRole("link", { name: "MH PT" })).toHaveAttribute("href", "https://mahagst.gov.in/pt");

    const numbers = within(drawer).getByLabelText("Proposed numbers");
    await user.clear(numbers);
    await user.type(numbers, "not json");
    await user.click(within(drawer).getByRole("button", { name: "Save numbers" }));
    expect(within(drawer).getByRole("alert")).toHaveTextContent(/JSON object/);
    expect(save).not.toHaveBeenCalled();
    // Valid JSON that is not an object is refused too.
    await user.clear(numbers);
    await user.type(numbers, "[[1]");
    await user.click(within(drawer).getByRole("button", { name: "Save numbers" }));
    expect(save).not.toHaveBeenCalled();

    await user.clear(numbers);
    await user.type(numbers, '{{"country": "IN"}');
    await user.click(within(drawer).getByRole("button", { name: "Save numbers" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("d1", { kind: "pt_slabs", proposed: { country: "IN" } }));

    await user.click(within(drawer).getByRole("button", { name: "Verify" }));
    expect(verify).not.toHaveBeenCalled();
    await user.type(within(drawer).getByLabelText(/Official links you checked/), "https://mahagst.gov.in/pt");
    await user.click(within(drawer).getByRole("button", { name: "Verify" }));
    await waitFor(() => expect(verify).toHaveBeenCalledWith("d1", ["https://mahagst.gov.in/pt"]));
  });

  it("approves a verified draft only after confirming", async () => {
    vi.spyOn(platformApi, "getRateDraft").mockResolvedValue(
      detail({ status: "verified", proposed: { country: "IN" }, sources_checked: ["https://mahagst.gov.in/pt"] }),
    );
    const approve = vi.spyOn(platformApi, "approveRateDraft").mockResolvedValue(detail({ status: "approved" }));
    const user = userEvent.setup();
    render(<RateChangesPage />);
    const drawer = await openDraft(user);
    await user.click(await within(drawer).findByRole("button", { name: "Approve" }));
    expect(approve).not.toHaveBeenCalled();
    const confirm = screen
      .getAllByRole("dialog")
      .filter((d) => d.textContent?.includes("Approve this rate change"))
      .pop() as HTMLElement;
    await user.click(within(confirm).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith("d1"));
  });

  it("rejects with a reason, and shows the server's refusal", async () => {
    vi.spyOn(platformApi, "getRateDraft").mockResolvedValue(detail());
    const reject = vi.spyOn(platformApi, "rejectRateDraft").mockRejectedValue(new Error("boom"));
    const user = userEvent.setup();
    render(<RateChangesPage />);
    const drawer = await openDraft(user);
    await user.click(await within(drawer).findByRole("button", { name: "Reject" }));
    expect(reject).not.toHaveBeenCalled();
    await user.type(within(drawer).getByLabelText("Why reject"), "Page change was a typo fix");
    await user.click(within(drawer).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(reject).toHaveBeenCalledWith("d1", "Page change was a typo fix"));
    expect(await within(drawer).findByRole("alert")).toBeInTheDocument();
  });

  it("offers no steps on a settled draft", async () => {
    vi.spyOn(platformApi, "getRateDraft").mockResolvedValue(detail({ status: "rejected", decision_note: "Typo fix" }));
    const user = userEvent.setup();
    render(<RateChangesPage />);
    const drawer = await openDraft(user);
    expect(await within(drawer).findByText("Rejected: Typo fix")).toBeInTheDocument();
    for (const name of ["Verify", "Approve", "Reject", "Save numbers"]) {
      expect(within(drawer).queryByRole("button", { name })).toBeNull();
    }
  });

  it("filters by status", async () => {
    const user = userEvent.setup();
    render(<RateChangesPage />);
    await screen.findByRole("table", { name: "Rate drafts" });
    await user.selectOptions(screen.getByLabelText("Show"), "verified");
    await waitFor(() => expect(platformApi.listRateDrafts).toHaveBeenLastCalledWith("verified"));
  });
});

describe("Official sources", () => {
  const SOURCE: RateSource = {
    id: "s1",
    country: "IN",
    state: null,
    scheme_group: "epf_esi",
    title: "EPFO rates",
    source_url: "https://www.epfindia.gov.in/rates",
    interval_months: 1,
    next_check_on: "2027-01-01",
    active: true,
    last_checked_on: null,
    last_result: "never",
    content_hash: null,
  };

  it("pauses a source and adds one", async () => {
    vi.spyOn(platformApi, "listRateSources").mockResolvedValue(page([SOURCE]));
    const update = vi.spyOn(platformApi, "updateRateSource").mockResolvedValue({ ...SOURCE, active: false });
    const create = vi.spyOn(platformApi, "createRateSource").mockResolvedValue(SOURCE);
    const user = userEvent.setup();
    render(<RateChangesPage />);
    await user.click(screen.getByRole("tab", { name: "Official sources" }));
    await user.click(await screen.findByRole("button", { name: "Pause EPFO rates" }));
    await waitFor(() => expect(update).toHaveBeenCalledWith("s1", { active: false }));

    await user.type(screen.getByLabelText("Title"), "ESIC rates");
    await user.type(screen.getByLabelText("Official link"), "https://www.esic.gov.in/rates");
    await user.click(screen.getByRole("button", { name: "Add source" }));
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ title: "ESIC rates", source_url: "https://www.esic.gov.in/rates", state: null }),
      ),
    );
  });
});
