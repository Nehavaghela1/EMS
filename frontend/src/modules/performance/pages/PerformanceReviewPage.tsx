import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import {
  listPerformanceCycles,
  listPerformanceGoals,
  submitManagerReview,
  getPerformanceSummary,
  finalizePerformanceSummary,
  reopenReview,
  type PerformanceCycle,
  type PerformanceGoal,
  type PerformanceSummary,
} from "../api";
import { getEmployee, listEmployees, type Employee } from "../../hr/api";
import { useAuth } from "../../../app/auth-context";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { canGrant } from "../../../app/useCan";

export function PerformanceReviewPage() {
  const { user } = useAuth();
  const { employeeId } = useParams<{ employeeId?: string }>();
  const navigate = useNavigate();
  const { notify } = useToast();

  const [employees, setEmployees] = useState<Employee[]>([]);
  const [selectedId, setSelectedId] = useState<string>(employeeId || "");
  const [employee, setEmployee] = useState<Employee | null>(null);
  const [activeCycle, setActiveCycle] = useState<PerformanceCycle | null>(null);
  const [goals, setGoals] = useState<PerformanceGoal[]>([]);
  const [summary, setSummary] = useState<PerformanceSummary | null>(null);
  const [loading, setLoading] = useState(true);

  // Review Modal state
  const [selectedGoal, setSelectedGoal] = useState<PerformanceGoal | null>(null);
  const [mgrRating, setMgrRating] = useState("4.0");
  const [mgrComments, setMgrComments] = useState("");
  const [submittingReview, setSubmittingReview] = useState(false);

  // Reopen Modal state
  const [reopenGoal, setReopenGoal] = useState<PerformanceGoal | null>(null);
  const [reopenReason, setReopenReason] = useState("");
  const [submittingReopen, setSubmittingReopen] = useState(false);

  // Finalize Summary Form state
  const [overallComments, setOverallComments] = useState("");
  const [salaryRevision, setSalaryRevision] = useState(true);
  const [incrementPercent, setIncrementPercent] = useState("10.00");
  const [finalizing, setFinalizing] = useState(false);

  useEffect(() => {
    loadEmployees();
  }, []);

  async function loadEmployees() {
    try {
      const res = await listEmployees({ page: 1, limit: 100 });
      // Remove signed-in user's own name from team member dropdown (K3)
      const filtered = res.items.filter((emp) => emp.id !== user?.employee?.id);
      setEmployees(filtered);
      if (!employeeId && filtered.length > 0) {
        setSelectedId(filtered[0].id);
      }
    } catch {
      // Non-critical
    }
  }

  useEffect(() => {
    const target = employeeId || selectedId;
    if (target) {
      fetchData(target);
    } else {
      setLoading(false);
    }
  }, [employeeId, selectedId]);

  async function fetchData(empId: string) {
    setLoading(true);
    try {
      const [empRes, cyclesRes, empGoals, sumRes] = await Promise.all([
        getEmployee(empId),
        listPerformanceCycles("active"),
        listPerformanceGoals(empId),
        getPerformanceSummary(empId),
      ]);
      setEmployee(empRes);
      if (cyclesRes.items.length > 0) {
        setActiveCycle(cyclesRes.items[0]);
      }
      setGoals(empGoals);
      setSummary(sumRes);
    } catch {
      notify("Failed to load employee evaluation data", "error");
    } finally {
      setLoading(false);
    }
  }

  async function handleSubmitManagerReview(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedGoal) return;
    setSubmittingReview(true);
    try {
      await submitManagerReview(selectedGoal.id, {
        rating: mgrRating,
        comments: mgrComments,
      });
      notify("Manager evaluation submitted successfully", "success");
      setSelectedGoal(null);
      setMgrComments("");
      const target = employeeId || selectedId;
      if (target) fetchData(target);
    } catch (err: unknown) {
      const parsed = parseApiError(err);
      notify(parsed.message || "Failed to submit manager rating", parsed.status === 409 ? "warning" : "error");
    } finally {
      setSubmittingReview(false);
    }
  }

  async function handleReopenReview(e: React.FormEvent) {
    e.preventDefault();
    if (!reopenGoal || !reopenGoal.self_review_id) return;
    setSubmittingReopen(true);
    try {
      await reopenReview(reopenGoal.self_review_id, {
        reason: reopenReason,
      });
      notify("Review reopened successfully", "success");
      setReopenGoal(null);
      setReopenReason("");
      const target = employeeId || selectedId;
      if (target) fetchData(target);
    } catch (err: unknown) {
      const parsed = parseApiError(err);
      notify(parsed.message || "Failed to reopen review", "error");
    } finally {
      setSubmittingReopen(false);
    }
  }

  async function handleFinalizeSummary(e: React.FormEvent) {
    e.preventDefault();
    const targetEmpId = employeeId || selectedId;
    if (!targetEmpId || !activeCycle) return;
    setFinalizing(true);
    try {
      const res = await finalizePerformanceSummary(targetEmpId, {
        cycle_id: activeCycle.id,
        overall_comments: overallComments,
        salary_revision_recommended: salaryRevision,
        recommended_increment_percent: salaryRevision ? incrementPercent : null,
      });
      setSummary(res);
      notify("Performance evaluation finalized successfully", "success");
    } catch (err: unknown) {
      const parsed = parseApiError(err);
      notify(parsed.message || "Failed to finalize summary", parsed.status === 409 ? "warning" : "error");
    } finally {
      setFinalizing(false);
    }
  }

  return (
    <div className="container">
      <div className="page-header flex justify-between align-center page-header-responsive">
        <div>
          <h1>Performance Review & Rating</h1>
          <p className="text-muted">
            Rate each goal your team member has self-rated. Your rating stays hidden from them until you submit it.
          </p>
        </div>
        {employees.length > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
            <label className="text-xs text-muted" style={{ fontWeight: 600 }}>Select Team Member:</label>
            <select
              value={selectedId}
              onChange={(e) => {
                setSelectedId(e.target.value);
                navigate(`/performance/review/${e.target.value}`);
              }}
              style={{ minWidth: "220px", padding: "6px 10px", fontSize: "0.85rem" }}
            >
              {employees.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.first_name} {emp.last_name || ""} ({emp.employee_code}) - {emp.position || "Staff"}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {employee && (
        <div className="card p-3 my-3" style={{ background: "#f8fafc", border: "1px solid #e2e8f0" }}>
          <div className="row-between align-center" style={{ flexWrap: "wrap", gap: "8px" }}>
            <div>
              <span className="text-xs text-muted block">Currently Reviewing</span>
              <strong style={{ fontSize: "1rem" }}>
                {employee.first_name} {employee.last_name || ""}
              </strong>{" "}
              <span className="text-xs text-muted">
                ({employee.employee_code} • {employee.position || "Staff"} • {employee.department_name || "General"})
              </span>
            </div>
            {activeCycle && (
              <span className="badge badge-primary">
                Active Cycle: {activeCycle.name}
              </span>
            )}
          </div>
        </div>
      )}

      {loading ? (
        <p className="mt-4">Loading appraisal review...</p>
      ) : (
        <div className="grid grid-3 gap-6 mt-4 performance-review-grid">
          {/* Goals & Reviews Column */}
          <div className="col-span-2 stack gap-4">
            <div className="card">
              <h3 className="mb-3">Assigned Goals & Self Evaluations</h3>
              {goals.length === 0 ? (
                <p className="text-muted">No goals set for this employee in the active cycle.</p>
              ) : (
                <div className="stack gap-4">
                  {goals.map((g) => {
                    const isDraftSelfReview = g.self_review_status === "draft";
                    const isSelfReviewSubmitted = g.self_review_status === "submitted";
                    const canRateAsManager = isSelfReviewSubmitted;

                    return (
                      <div key={g.id} className="p-4 border rounded stack gap-2">
                        <div className="flex justify-between align-center">
                          <strong className="text-base">{g.title}</strong>
                          <span className="badge badge-outline">Weightage: {g.weightage}%</span>
                        </div>
                        <p className="text-sm text-muted">{g.description || "No description"}</p>
                        <div className="text-xs">
                          Target Metric: <strong>{g.target_value || "N/A"}</strong>
                        </div>

                        {/* Self Rating */}
                        <div className="p-3 bg-muted rounded flex justify-between align-center mt-2">
                          <div>
                            <span className="text-xs text-muted block">Self Evaluation</span>
                            <span className="text-sm">{g.self_comments || "No comments"}</span>
                          </div>
                          {isDraftSelfReview ? (
                            <span className="badge badge-warning">Draft</span>
                          ) : g.self_rating ? (
                            <span className="badge badge-success font-mono">{g.self_rating} / 5.0</span>
                          ) : (
                            <span className="text-muted text-xs">Self rating pending</span>
                          )}
                        </div>

                        {/* Action */}
                        <div className="stack gap-1 mt-2 align-end">
                          <div className="flex gap-2 justify-end">
                            {canGrant(user, "performance.reviews", "operate", "company") && isSelfReviewSubmitted && g.self_review_id && (
                              <button
                                className="btn btn-sm btn-outline text-amber-600"
                                onClick={() => {
                                  setReopenGoal(g);
                                  setReopenReason("");
                                }}
                              >
                                Reopen Review
                              </button>
                            )}
                            <button
                              className="btn btn-sm btn-primary"
                              disabled={!canRateAsManager}
                              onClick={() => setSelectedGoal(g)}
                            >
                              Rate Goal as Manager
                            </button>
                          </div>
                          {!canRateAsManager && (
                            <p className="text-xs text-muted text-right m-0">
                              Employee must submit their self-review before manager review can be submitted.
                            </p>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Final Summary Column */}
          <div className="stack gap-4">
            <div className="card p-6 stack gap-4">
              <h3>Evaluation Summary</h3>

              {summary ? (
                <div className="stack gap-3 p-4 bg-success-subtle border border-success rounded">
                  <div>
                    <span className="text-xs text-muted block">FINAL WEIGHTED RATING</span>
                    <span className="text-3xl fw-bold text-success">
                      {summary.final_rating ? `${summary.final_rating} / 5.0` : "Pending"}
                    </span>
                  </div>
                  {summary.overall_comments && (
                    <div>
                      <span className="text-xs text-muted block">Manager / HR Comments</span>
                      <p className="text-sm">{summary.overall_comments}</p>
                    </div>
                  )}
                  {summary.salary_revision_recommended && (
                    <div className="p-2 bg-white rounded border text-xs">
                      ✅ Recommended Increment: <strong>{summary.recommended_increment_percent}%</strong>
                    </div>
                  )}
                </div>
              ) : (
                <form onSubmit={handleFinalizeSummary} className="stack gap-4">
                  <p className="text-sm text-muted">
                    Finalize evaluation rating for the cycle based on weighted goal scores.
                  </p>

                  <div>
                    <label>Overall Comments</label>
                    <textarea
                      rows={3}
                      placeholder="Overall performance summary..."
                      value={overallComments}
                      onChange={(e) => setOverallComments(e.target.value)}
                    />
                  </div>

                  <label className="flex gap-2 align-center text-sm">
                    <input
                      type="checkbox"
                      checked={salaryRevision}
                      onChange={(e) => setSalaryRevision(e.target.checked)}
                    />
                    Recommend Salary Increment / Revision
                  </label>

                  {salaryRevision && (
                    <div>
                      <label>Recommended Increment (%)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={incrementPercent}
                        onChange={(e) => setIncrementPercent(e.target.value)}
                        required
                      />
                    </div>
                  )}

                  <button type="submit" className="btn btn-primary" disabled={finalizing}>
                    {finalizing ? "Finalizing..." : "Finalize Evaluation"}
                  </button>
                </form>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Modal: Rate Goal */}
      {selectedGoal && (
        <div className="modal-backdrop" onClick={() => setSelectedGoal(null)}>
          <div className="modal card max-w-md performance-goal-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Rate Goal: {selectedGoal.title}</h2>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => setSelectedGoal(null)}
                title="Close"
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleSubmitManagerReview} className="stack gap-4 my-2">
              <div className="field">
                <label>Manager Rating (1.0 to 5.0)</label>
                <div style={{ display: "flex", alignItems: "center", gap: "6px", margin: "6px 0" }}>
                  {[1, 2, 3, 4, 5].map((star) => {
                    const currentVal = parseFloat(mgrRating) || 0;
                    const isFilled = star <= currentVal;
                    return (
                      <button
                        key={star}
                        type="button"
                        onClick={() => setMgrRating(`${star}.0`)}
                        style={{
                          background: "none",
                          border: "none",
                          cursor: "pointer",
                          fontSize: "1.75rem",
                          lineHeight: 1,
                          padding: "2px",
                          color: isFilled ? "#eab308" : "#d1d5db",
                          transition: "transform 0.1s ease, color 0.1s ease",
                        }}
                        onMouseEnter={(e) => (e.currentTarget.style.transform = "scale(1.2)")}
                        onMouseLeave={(e) => (e.currentTarget.style.transform = "scale(1)")}
                        title={`${star}.0 Stars`}
                      >
                        ★
                      </button>
                    );
                  })}
                  <span style={{ marginLeft: "10px", fontWeight: 600, fontSize: "0.95rem", color: "var(--color-heading, #111827)" }}>
                    {mgrRating === "5.0"
                      ? "5.0 — Outstanding / Exceeds Expectations"
                      : mgrRating === "4.0"
                      ? "4.0 — Exceeds Expectations"
                      : mgrRating === "3.0"
                      ? "3.0 — Meets Expectations"
                      : mgrRating === "2.0"
                      ? "2.0 — Needs Improvement"
                      : "1.0 — Unsatisfactory"}
                  </span>
                </div>
              </div>

              <div className="field">
                <label>Manager Feedback & Comments</label>
                <textarea
                  rows={4}
                  placeholder="Feedback on employee's achievements and performance..."
                  value={mgrComments}
                  onChange={(e) => setMgrComments(e.target.value)}
                  required
                />
              </div>

              <div className="flex gap-2 justify-end mt-4">
                <button type="button" className="btn btn-ghost" onClick={() => setSelectedGoal(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submittingReview}>
                  {submittingReview ? "Saving..." : "Save"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Reopen Review Modal */}
      {reopenGoal && (
        <div className="modal-backdrop">
          <div className="modal" style={{ maxWidth: "500px" }}>
            <h3 className="mb-2">Reopen Self Review</h3>
            <p className="text-sm text-muted mb-4">
              Reopening will return this self-review to draft status so the employee can modify their comments and rating. A reason is required for the audit trail.
            </p>

            <form onSubmit={handleReopenReview} className="stack gap-4">
              <div className="field">
                <label>Reason for Reopening</label>
                <textarea
                  rows={4}
                  placeholder="Explain why this review is being reopened..."
                  value={reopenReason}
                  onChange={(e) => setReopenReason(e.target.value)}
                  required
                />
              </div>

              <div className="flex gap-2 justify-end mt-4">
                <button type="button" className="btn btn-ghost" onClick={() => setReopenGoal(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submittingReopen || !reopenReason.trim()}>
                  {submittingReopen ? "Reopening..." : "Confirm Reopen"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
