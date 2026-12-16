import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { CelebrationsCard } from "../components/CelebrationsCard";
import * as hrApi from "../../hr/api";

describe("CelebrationsCard", () => {
  beforeEach(() => vi.restoreAllMocks());

  function renderCard() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={qc}>
        <CelebrationsCard />
      </QueryClientProvider>,
    );
  }

  it("renders upcoming birthdays and work anniversaries", async () => {
    vi.spyOn(hrApi, "fetchCelebrations").mockResolvedValue([
      { employee_id: "e1", full_name: "Ada Lovelace", kind: "birthday", date: "2026-12-18", years: null },
      { employee_id: "e2", full_name: "Alan Turing", kind: "anniversary", date: "2026-12-20", years: 3 },
    ]);
    renderCard();
    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();
    expect(screen.getByText("Birthday")).toBeInTheDocument();
    expect(screen.getByText("Alan Turing")).toBeInTheDocument();
    expect(screen.getByText("3-year work anniversary")).toBeInTheDocument();
  });

  it("renders EmptyState when there are no upcoming celebrations", async () => {
    vi.spyOn(hrApi, "fetchCelebrations").mockResolvedValue([]);
    renderCard();
    expect(await screen.findByText("No upcoming celebrations")).toBeInTheDocument();
  });
});
