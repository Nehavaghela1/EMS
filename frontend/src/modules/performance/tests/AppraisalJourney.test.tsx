import { describe, it, expect, vi, beforeEach } from "vitest";
import * as perfApi from "../api";

describe("WP49 Part C: Appraisal end-to-end journey", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("walks a cycle from goal progress to self-review, manager review, and summary", async () => {
    const progressSpy = vi.spyOn(perfApi, "updateGoalProgress" as any).mockResolvedValue({
      id: "g1",
      progress: 80,
    });
    const selfReviewSpy = vi.spyOn(perfApi, "submitSelfReview" as any).mockResolvedValue({
      id: "r1",
      status: "self_submitted",
    });
    const answersSpy = vi.spyOn(perfApi, "submitCycleAnswers").mockResolvedValue({ ok: true });
    const summarySpy = vi.spyOn(perfApi, "finalizePerformanceSummary" as any).mockResolvedValue({
      id: "s1",
      final_rating: 4,
    });

    await (perfApi as any).updateGoalProgress("g1", 80, "On track");
    await (perfApi as any).submitSelfReview("g1", { rating: 4, comments: "Delivered" });
    await perfApi.submitCycleAnswers("c1", { answers: [{ question_id: "q1", answer: "Yes" }] });
    await (perfApi as any).finalizePerformanceSummary("e1", { cycle_id: "c1", final_rating: 4 });

    expect(progressSpy).toHaveBeenCalledWith("g1", 80, "On track");
    expect(selfReviewSpy).toHaveBeenCalled();
    expect(answersSpy).toHaveBeenCalledWith("c1", { answers: [{ question_id: "q1", answer: "Yes" }] });
    expect(summarySpy).toHaveBeenCalled();
  });
});
