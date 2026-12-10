import { render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { CareerHistoryCard } from "../components/CareerHistoryCard";
import * as hrApi from "../api";

describe("Package 6.5: career history", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("lists each change with its date, from and to", async () => {
    const get = vi.spyOn(hrApi, "getCareerHistory").mockResolvedValue([
      { field: "department", old_value: "Sales", new_value: "Ops", effective_date: "2026-12-10", recorded_at: "2026-12-10T10:00:00Z" },
      { field: "position", old_value: null, new_value: "Rep", effective_date: "2025-04-01", recorded_at: "2025-04-01T10:00:00Z" },
    ]);
    render(<CareerHistoryCard employeeId="e1" />);
    const rows = await screen.findAllByRole("row");
    expect(get).toHaveBeenCalledWith("e1");
    expect(within(rows[1]).getByText("Department")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Sales")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Ops")).toBeInTheDocument();
    expect(within(rows[2]).getByText("—")).toBeInTheDocument();
    expect(within(rows[2]).getByText("2025-04-01")).toBeInTheDocument();
  });

  it("says when nothing is recorded", async () => {
    vi.spyOn(hrApi, "getCareerHistory").mockResolvedValue([]);
    render(<CareerHistoryCard employeeId="e1" />);
    expect(await screen.findByText(/no changes recorded yet/i)).toBeInTheDocument();
  });
});
