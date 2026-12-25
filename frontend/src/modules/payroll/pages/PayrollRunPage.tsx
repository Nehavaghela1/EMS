import { useState, useEffect, useMemo } from "react";
import {
  listPayrollRuns,
  createPayrollRun,
  getPayrollRunDetail,
  approvePayrollRun,
  deletePayrollRun,
  downloadPaymentFile,
  unlockPayrollRunAttendance,
  relockPayrollRunAttendance,
  type PayrollRun,
  type PayrollRunDetail,
} from "../api";
import { listEmployees, type Employee } from "../../hr/api";
import { getMyCompany, type CompanyResponse } from "../../identity/api";
import { useAuth } from "../../../app/auth-context";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { PayrunSixStepSection } from "../components/PayrunSixStepSection";
import { ReviewAllEmployeesModal } from "../components/ReviewAllEmployeesModal";
import { PayPeriodStrip, payPeriods } from "../components/PayPeriodStrip";
import { canGrant } from "../../../app/useCan";


/** Days in a 1-based month (30 for November, 28 or 29 for February). */
function daysInMonth(year: number, month: number): number {
  return new Date(year, month, 0).getDate();
}

/**
 * /payroll/run — the six-step pay run (PAYRUN_SPEC Parts B to E). Pick a period on the
 * month strip (or any run in the history, which also holds off-cycle and final settlement
 * runs); the run opens on the six steps, Preview / Review all / Finalize, and after
 * Finalize the outcome, payslips, payments and payment records. The run's overflow menu
 * keeps the summary CSV, the bank advice file, attendance unlock / re-lock for a paid run,
 * and cancelling a draft run. The old single-screen run (approve button, summary card,
 * employee table, send-payslip dialog, payout banner) was removed as a duplicate.
 */
export function PayrollRunPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const [runs, setRuns] = useState<PayrollRun[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);

  // Trigger Run Modal
  const [showRunModal, setShowRunModal] = useState(false);
  const [runMonth, setRunMonth] = useState<number>(new Date().getMonth() + 1);
  const [runYear, setRunYear] = useState<number>(new Date().getFullYear());
  const [runType, setRunType] = useState<string>("regular");
  const [startingRun, setStartingRun] = useState(false);

  // Attendance Unlock / Relock Modal
  const [showAttendanceModal, setShowAttendanceModal] = useState(false);
  const [attendanceModalMode, setAttendanceModalMode] = useState<"unlock" | "relock">("unlock");
  const [attendanceReason, setAttendanceReason] = useState("");
  const [submittingAttendance, setSubmittingAttendance] = useState(false);

  // Detail View Modal
  const [selectedRunDetail, setSelectedRunDetail] = useState<PayrollRunDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [company, setCompany] = useState<CompanyResponse | null>(null);

  const employeeMap = useMemo(() => {
    const map = new Map<string, Employee>();
    for (const emp of employees) {
      map.set(emp.id, emp);
    }
    return map;
  }, [employees]);
  const employeeNames = useMemo(() => {
    const names: Record<string, string> = {};
    for (const emp of employees) {
      names[emp.id] = [emp.first_name, emp.last_name].filter(Boolean).join(" ");
    }
    return names;
  }, [employees]);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [selectedPeriod, setSelectedPeriod] = useState(() => {
    const now = new Date();
    return { year: now.getFullYear(), month: now.getMonth() + 1 };
  });
  const periods = useMemo(
    () => payPeriods(runs, company?.created_at ?? null, new Date()),
    [runs, company],
  );

  useEffect(() => {
    fetchRuns();
    fetchEmployees();
    fetchCompany();
  }, []);

  async function fetchCompany() {
    try {
      const comp = await getMyCompany();
      setCompany(comp);
    } catch {
      // Non-critical
    }
  }

  async function fetchEmployees() {
    try {
      const res = await listEmployees({ page: 1, limit: 100 });
      setEmployees(res.items);
    } catch {
      // Non-critical, fallback to truncated IDs
    }
  }

  async function fetchRuns() {
    setLoading(true);
    try {
      const res = await listPayrollRuns();
      setRuns(res.items);
    } catch {
      notify("Failed to load payroll runs", "error");
    } finally {
      setLoading(false);
    }
  }

  async function handleStartRun(e: React.FormEvent) {
    e.preventDefault();
    setStartingRun(true);
    try {
      await createPayrollRun(runMonth, runYear, runType);
      notify("Payroll run created successfully", "success");
      setShowRunModal(false);
      fetchRuns();
    } catch (err: unknown) {
      const parsed = parseApiError(err);
      if (parsed.status === 409 || parsed.code === "conflict") {
        notify(parsed.message || "A payroll run for this period already exists.", "warning");
      } else {
        notify(parsed.message || "Failed to start payroll run", "error");
      }
    } finally {
      setStartingRun(false);
    }
  }

  async function handleViewDetail(runId: string) {
    setLoadingDetail(true);
    try {
      const detail = await getPayrollRunDetail(runId);
      setSelectedRunDetail(detail);
    } catch {
      notify("Failed to load run details", "error");
    } finally {
      setLoadingDetail(false);
    }
  }

  async function handleDownloadBankAdvice(runId: string) {
    try {
      await downloadPaymentFile(runId);
      notify("Bank advice downloaded.", "success");
    } catch (err) {
      // e.g. 409 for a run that is not approved yet (BUG-048)
      notify(parseApiError(err).message, "error");
    }
  }

  // Called by the six-step Finalize, after the readiness gate passes.
  async function handleApproveRun(runId: string) {
    try {
      const updatedRun = await approvePayrollRun(runId);
      notify("Payroll run approved! Payslips are now visible to employees.", "success");
      if (selectedRunDetail) {
        setSelectedRunDetail({ ...selectedRunDetail, run: updatedRun });
      }
      fetchRuns();
    } catch {
      notify("Failed to approve payroll run", "error");
    }
  }

  // Delete Draft Run
  const [runToDelete, setRunToDelete] = useState<PayrollRun | null>(null);
  const [deletingRun, setDeletingRun] = useState(false);

  async function handleDeleteRun() {
    if (!runToDelete) return;
    setDeletingRun(true);
    try {
      await deletePayrollRun(runToDelete.id);
      notify("Draft payroll run cancelled and deleted.", "success");
      setRunToDelete(null);
      fetchRuns();
    } catch (err) {
      notify(parseApiError(err).message || "Failed to delete payroll run", "error");
    } finally {
      setDeletingRun(false);
    }
  }

  async function handleAttendanceAction(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRunDetail) return;
    const trimmed = attendanceReason.trim();
    if (!trimmed) {
      notify("A valid reason between 1 and 500 characters is required.", "error");
      return;
    }
    setSubmittingAttendance(true);
    try {
      let updatedRun: PayrollRun;
      if (attendanceModalMode === "unlock") {
        updatedRun = await unlockPayrollRunAttendance(selectedRunDetail.run.id, trimmed);
        notify("Attendance successfully unlocked for this period.", "success");
      } else {
        updatedRun = await relockPayrollRunAttendance(selectedRunDetail.run.id, trimmed);
        notify("Attendance successfully re-locked for this period.", "success");
      }
      setSelectedRunDetail({ ...selectedRunDetail, run: updatedRun });
      setShowAttendanceModal(false);
      setAttendanceReason("");
      fetchRuns();
    } catch (err) {
      notify(parseApiError(err).message || "Failed to update attendance lock state", "error");
    } finally {
      setSubmittingAttendance(false);
    }
  }


  // Filter in Payroll History (Screen 2): "All", "regular", "off_cycle", "final_settlement"
  const [payrollTypeFilter, setPayrollTypeFilter] = useState<string>("All");

  const [showExportMenu, setShowExportMenu] = useState(false);

  const MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
  ];

  // Filtered runs for Payroll History tab
  const filteredRuns = useMemo(() => {
    if (payrollTypeFilter === "All") return runs;
    return runs.filter((r) => r.run_type.toLowerCase() === payrollTypeFilter.toLowerCase());
  }, [runs, payrollTypeFilter]);

  // If a run is selected for viewing (Screen 3: Full Zoho Pay Run Details page)
  if (selectedRunDetail || loadingDetail) {
    if (loadingDetail && !selectedRunDetail) {
      return (
        <div style={{ background: "#f8fafc", minHeight: "100vh", padding: "3rem", display: "flex", alignItems: "center", justifyContent: "center", gap: "10px" }}>
          <div className="spinner" />
          <span style={{ color: "#64748b", fontSize: "0.9rem" }}>Loading pay run details…</span>
        </div>
      );
    }
    if (!selectedRunDetail) return null;

    const r = selectedRunDetail.run;
    const monthName = MONTH_NAMES[r.month - 1];
    const isPaid = r.status === "approved" || r.status === "paid";
    const isHrOrOwner = canGrant(user, "payroll.runs", "operate", "company");

    return (
      <div style={{ background: "#f8fafc", minHeight: "100vh", padding: "1.5rem 2rem" }}>
        {/* Back Link & Header Bar (Screen 3) */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1.25rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <button
              type="button"
              onClick={() => setSelectedRunDetail(null)}
              style={{
                background: "#ffffff",
                border: "1px solid #cbd5e1",
                borderRadius: "6px",
                width: "32px",
                height: "32px",
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                cursor: "pointer",
                color: "#475569",
              }}
              title="Back to Pay Runs"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="15 18 9 12 15 6" />
              </svg>
            </button>
            <h1 style={{ fontSize: "1.3rem", fontWeight: 700, color: "#0f172a", margin: 0, display: "flex", alignItems: "center", gap: "10px" }}>
              <span>Regular Payroll for {monthName} {r.year}</span>
              <span
                style={{
                  fontSize: "0.72rem",
                  fontWeight: 700,
                  letterSpacing: "0.05em",
                  padding: "2px 8px",
                  borderRadius: "4px",
                  background: isPaid ? "#dcfce7" : "#fef3c7",
                  color: isPaid ? "#15803d" : "#b45309",
                  border: `1px solid ${isPaid ? "#bbf7d0" : "#fde68a"}`,
                  textTransform: "uppercase",
                }}
              >
                {isPaid ? "PAID" : r.status.replace("_", " ")}
              </span>
            </h1>
          </div>

          {/* Action buttons (Screen 3 top-right) */}
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <div style={{ position: "relative" }}>
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                style={{ background: "#ffffff", border: "1px solid #cbd5e1", color: "#475569", padding: "6px 10px", borderRadius: "6px", fontWeight: 700 }}
                onClick={() => setShowExportMenu(!showExportMenu)}
                title="More Options / Actions"
              >
                •••
              </button>

              {showExportMenu && (
                <div
                  style={{
                    position: "absolute",
                    right: 0,
                    top: "100%",
                    marginTop: "6px",
                    background: "#ffffff",
                    border: "1px solid #cbd5e1",
                    borderRadius: "8px",
                    boxShadow: "0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05)",
                    zIndex: 200,
                    width: "210px",
                    overflow: "hidden",
                  }}
                  onClick={() => setShowExportMenu(false)}
                >
                  <button
                    type="button"
                    style={{
                      width: "100%",
                      textAlign: "left",
                      background: "transparent",
                      border: "none",
                      padding: "10px 14px",
                      fontSize: "0.84rem",
                      color: "#334155",
                      cursor: "pointer",
                      display: "flex",
                      alignItems: "center",
                      gap: "8px",
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.background = "#f1f5f9")}
                    onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
                    onClick={() => {
                      const headers = ["Employee Code", "Employee Name", "CTC Snapshot", "Gross Salary", "Deductions", "Net Salary"];
                      const rows = selectedRunDetail.items.map((it) => {
                        const emp = employeeMap.get(it.employee_id);
                        const empCode = emp?.employee_code || "";
                        const name = emp ? `${emp.first_name} ${emp.last_name || ""}`.trim() : "";
                        const formatAmount = (val: string | number | null | undefined) =>
                          Number(val || 0).toFixed(2);
                        return [
                          empCode,
                          `"${name.replace(/"/g, '""')}"`,
                          formatAmount(it.ctc_snapshot),
                          formatAmount(it.gross_salary),
                          formatAmount(it.total_deductions),
                          formatAmount(it.net_salary),
                        ].join(",");
                      });
                      const csv = "data:text/csv;charset=utf-8," + [headers.join(","), ...rows].join("\n");
                      const link = document.createElement("a");
                      link.setAttribute("href", encodeURI(csv));
                      link.setAttribute("download", `Payroll_${monthName}_${r.year}.csv`);
                      document.body.appendChild(link);
                      link.click();
                      document.body.removeChild(link);
                      notify("Payroll CSV export downloaded successfully.", "success");
                    }}
                  >
                    <span>📊</span>
                    <span>Export Payroll Summary (CSV)</span>
                  </button>

                  <button
                    type="button"
                    style={{
                      width: "100%",
                      textAlign: "left",
                      background: "transparent",
                      border: "none",
                      padding: "10px 14px",
                      fontSize: "0.84rem",
                      color: "#334155",
                      cursor: "pointer",
                      display: "flex",
                      alignItems: "center",
                      gap: "8px",
                    }}
                    onMouseEnter={(e) => (e.currentTarget.style.background = "#f1f5f9")}
                    onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
                    onClick={() => handleDownloadBankAdvice(r.id)}
                  >
                    <span>🏦</span>
                    <span>Download Bank Advice</span>
                  </button>

                  {isPaid && isHrOrOwner && (
                    <button
                      type="button"
                      style={{
                        width: "100%",
                        textAlign: "left",
                        background: "transparent",
                        border: "none",
                        padding: "10px 14px",
                        fontSize: "0.84rem",
                        color: r.is_attendance_unlocked ? "#d97706" : "#2563eb",
                        borderTop: "1px solid #f1f5f9",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "center",
                        gap: "8px",
                      }}
                      onMouseEnter={(e) => (e.currentTarget.style.background = "#f8fafc")}
                      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
                      onClick={() => {
                        setAttendanceModalMode(r.is_attendance_unlocked ? "relock" : "unlock");
                        setAttendanceReason("");
                        setShowAttendanceModal(true);
                      }}
                    >
                      <span>{r.is_attendance_unlocked ? "🔒" : "🔓"}</span>
                      <span>{r.is_attendance_unlocked ? "Re-lock Attendance" : "Unlock Attendance"}</span>
                    </button>
                  )}

                  {!isPaid && (
                    <button
                      type="button"
                      style={{
                        width: "100%",
                        textAlign: "left",
                        background: "transparent",
                        border: "none",
                        padding: "10px 14px",
                        fontSize: "0.84rem",
                        color: "#dc2626",
                        borderTop: "1px solid #f1f5f9",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "center",
                        gap: "8px",
                      }}
                      onMouseEnter={(e) => (e.currentTarget.style.background = "#fef2f2")}
                      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
                      onClick={() => setRunToDelete(r)}
                    >
                      <span>🗑️</span>
                      <span>Cancel / Delete Draft Run</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Package 8b F1 (spec 8.9): the six-step pay run is this screen's working area */}
        <PayrunSixStepSection
          run={r}
          onApprove={handleApproveRun}
          onRunChanged={handleViewDetail}
          onReviewAll={() => setReviewOpen(true)}
        />
        <ReviewAllEmployeesModal
          open={reviewOpen}
          runId={r.id}
          year={r.year}
          month={r.month}
          names={employeeNames}
          onClose={() => setReviewOpen(false)}
        />

        {/* Attendance Lock / Unlock Banner for Paid Runs */}
        {isPaid && (
          <div
            style={{
              background: r.is_attendance_unlocked ? "#fffbeb" : "#f8fafc",
              border: `1px solid ${r.is_attendance_unlocked ? "#fef3c7" : "#e2e8f0"}`,
              borderRadius: "10px",
              padding: "1rem 1.25rem",
              marginBottom: "1.25rem",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "1rem",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <span style={{ fontSize: "1.25rem" }}>{r.is_attendance_unlocked ? "🔓" : "🔒"}</span>
              <div>
                <div style={{ fontSize: "0.88rem", fontWeight: 700, color: r.is_attendance_unlocked ? "#b45309" : "#334155" }}>
                  {r.is_attendance_unlocked ? "Attendance Unlocked" : "Attendance Locked"}
                </div>
                <div style={{ fontSize: "0.8rem", color: "#64748b", marginTop: "2px" }}>
                  {r.is_attendance_unlocked ? (
                    <span>
                      Unlocked on {r.attendance_unlocked_at ? new Date(r.attendance_unlocked_at).toLocaleString() : "recently"}
                      {r.attendance_unlocked_by && ` by ${employeeMap.get(r.attendance_unlocked_by)?.first_name || "Admin"}`}.
                      {r.attendance_unlock_reason && ` Reason: "${r.attendance_unlock_reason}"`}
                    </span>
                  ) : (
                    <span>Attendance for this period was sealed when payroll was paid.</span>
                  )}
                </div>
              </div>
            </div>

            {isHrOrOwner && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setAttendanceModalMode(r.is_attendance_unlocked ? "relock" : "unlock");
                  setAttendanceReason("");
                  setShowAttendanceModal(true);
                }}
                style={{
                  background: r.is_attendance_unlocked ? "#fef3c7" : "#ffffff",
                  color: r.is_attendance_unlocked ? "#b45309" : "#2563eb",
                  border: `1px solid ${r.is_attendance_unlocked ? "#fde68a" : "#cbd5e1"}`,
                  padding: "6px 14px",
                  borderRadius: "6px",
                  fontWeight: 600,
                  fontSize: "0.82rem",
                  cursor: "pointer",
                }}
              >
                {r.is_attendance_unlocked ? "Re-lock Attendance" : "Unlock Attendance"}
              </button>
            )}
          </div>
        )}
        {/* Delete / Cancel Run confirmation dialog */}
        <ConfirmDialog
          open={Boolean(runToDelete)}
          title="Cancel Draft Payroll Run?"
          message="Are you sure you want to cancel and delete this draft payroll run?"
          confirmLabel="Cancel Run"
          danger
          busy={deletingRun}
          onConfirm={handleDeleteRun}
          onCancel={() => setRunToDelete(null)}
        />

        {/* Attendance Unlock / Relock Modal */}
        {showAttendanceModal && (
          <div
            className="modal-backdrop"
            style={{
              position: "fixed",
              top: 0,
              left: 0,
              right: 0,
              bottom: 0,
              background: "rgba(15, 23, 42, 0.5)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              zIndex: 1000,
              padding: "20px",
            }}
          >
            <div
              className="modal-dialog"
              style={{
                background: "#ffffff",
                borderRadius: "12px",
                width: "100%",
                maxWidth: "520px",
                boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
                overflow: "hidden",
              }}
            >
              <form onSubmit={handleAttendanceAction}>
                <div
                  className="modal-header"
                  style={{
                    padding: "1.25rem 1.5rem",
                    borderBottom: "1px solid #e2e8f0",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                  }}
                >
                  <h3 style={{ margin: 0, fontSize: "1.15rem", fontWeight: 700, color: "#0f172a" }}>
                    {attendanceModalMode === "unlock" ? "Unlock Attendance for Correction" : "Re-lock Attendance"}
                  </h3>
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    onClick={() => setShowAttendanceModal(false)}
                    style={{ border: "none", background: "transparent", fontSize: "1.2rem", cursor: "pointer", color: "#64748b" }}
                  >
                    ✕
                  </button>
                </div>

                <div style={{ padding: "1.5rem" }}>
                  <p style={{ margin: "0 0 1rem 0", fontSize: "0.85rem", color: "#475569", lineHeight: 1.5 }}>
                    {attendanceModalMode === "unlock"
                      ? "Unlocking attendance allows HR and managers to modify attendance and regularization records for this paid payroll period. This action is audited."
                      : "Re-locking attendance prevents any further modifications to attendance records for this payroll period. This action is audited."}
                  </p>

                  <div style={{ marginBottom: "1rem" }}>
                    <label style={{ display: "block", fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "6px" }}>
                      Reason for {attendanceModalMode === "unlock" ? "Unlocking" : "Re-locking"} *
                    </label>
                    <textarea
                      required
                      rows={3}
                      value={attendanceReason}
                      onChange={(e) => setAttendanceReason(e.target.value)}
                      placeholder={
                        attendanceModalMode === "unlock"
                          ? "e.g., HR audit ticket #8942: punch clock correction"
                          : "e.g., Audit correction completed, sealing attendance again"
                      }
                      maxLength={500}
                      style={{
                        width: "100%",
                        padding: "8px 12px",
                        fontSize: "0.85rem",
                        border: "1px solid #cbd5e1",
                        borderRadius: "6px",
                        outline: "none",
                        boxSizing: "border-box",
                      }}
                    />
                    <div style={{ fontSize: "0.72rem", color: "#94a3b8", textAlign: "right", marginTop: "4px" }}>
                      {attendanceReason.length}/500
                    </div>
                  </div>
                </div>

                <div
                  className="modal-footer"
                  style={{
                    padding: "1rem 1.5rem",
                    background: "#f8fafc",
                    borderTop: "1px solid #e2e8f0",
                    display: "flex",
                    justifyContent: "flex-end",
                    gap: "10px",
                  }}
                >
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setShowAttendanceModal(false)}
                    disabled={submittingAttendance}
                    style={{ border: "1px solid #cbd5e1", borderRadius: "6px", padding: "6px 14px", cursor: "pointer" }}
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="btn btn-primary btn-sm"
                    disabled={submittingAttendance || !attendanceReason.trim()}
                    style={{
                      background: attendanceModalMode === "unlock" ? "#2563eb" : "#d97706",
                      borderColor: attendanceModalMode === "unlock" ? "#2563eb" : "#d97706",
                      borderRadius: "6px",
                      padding: "6px 18px",
                      fontWeight: 600,
                      color: "#ffffff",
                      cursor: submittingAttendance || !attendanceReason.trim() ? "not-allowed" : "pointer",
                    }}
                  >
                    {submittingAttendance
                      ? "Saving…"
                      : attendanceModalMode === "unlock"
                        ? "Confirm Unlock"
                        : "Confirm Re-lock"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

      </div>
    );
  }

  // The run list: pay group, the month strip (P13, P14) and every run in the history.
  return (
    <div style={{ background: "#f8fafc", minHeight: "100vh", padding: "1.5rem 2.5rem" }}>
      {/* Package 8b F3 (P13, P14): pay group selector and the month strip */}
      <div className="mb-3 flex flex-col gap-0.5">
        <label className="text-xs text-slate-500" htmlFor="pay-group">
          Pay group
        </label>
        <select id="pay-group" className="w-60 rounded border border-slate-300 px-2 py-1 text-sm" defaultValue="default">
          <option value="default">Default pay group</option>
        </select>
        {company && <span className="text-xs text-slate-600">{company.name}</span>}
      </div>
      <PayPeriodStrip
        periods={periods}
        selected={selectedPeriod}
        onSelect={(p) => {
          setSelectedPeriod({ year: p.year, month: p.month });
          if (p.run) {
            void handleViewDetail(p.run.id);
          } else if (p.state === "PENDING" || p.state === "CURRENT") {
            setRunMonth(p.month);
            setRunYear(p.year);
            setShowRunModal(true);
          }
        }}
      />
      {/* Every run, including off-cycle and final settlement runs and periods older than
          the month strip shows: the only way to open those, so it stays. */}
      <section aria-label="Pay run history">
        <h2 style={{ fontSize: "1rem", fontWeight: 700, color: "#0f172a", margin: "0 0 0.75rem" }}>Pay run history</h2>
        <div>
          {/* Top Bar: Filter dropdown + Action icons (Screen 2) */}
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              <span style={{ fontSize: "0.84rem", color: "#64748b" }}>Payroll Type:</span>
              <select
                value={payrollTypeFilter}
                onChange={(e) => setPayrollTypeFilter(e.target.value)}
                style={{
                  background: "#ffffff",
                  border: "1px solid #cbd5e1",
                  borderRadius: "6px",
                  padding: "4px 10px",
                  fontSize: "0.84rem",
                  color: "#0f172a",
                  fontWeight: 600,
                }}
              >
                <option value="All">All</option>
                <option value="regular">Regular Payroll</option>
                <option value="off_cycle">Off-Cycle Payroll</option>
                <option value="final_settlement">Bulk Final Settlement Payroll</option>
              </select>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              <button
                type="button"
                onClick={() => setShowRunModal(true)}
                style={{
                  background: "#2563eb",
                  color: "#ffffff",
                  border: "none",
                  padding: "6px 14px",
                  borderRadius: "6px",
                  fontSize: "0.82rem",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                + Create Pay Run
              </button>
            </div>
          </div>

          {/* Clean Zoho Table (Screen 2) */}
          <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", overflow: "hidden", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.84rem" }}>
              <thead>
                <tr style={{ borderBottom: "1px solid #e2e8f0", color: "#64748b", fontSize: "0.72rem", textTransform: "uppercase", letterSpacing: "0.04em", textAlign: "left" }}>
                  <th style={{ padding: "12px 16px" }}>PAY DATE</th>
                  <th style={{ padding: "12px 16px" }}>PAYROLL TYPE</th>
                  <th style={{ padding: "12px 16px" }}>DETAILS</th>
                  <th style={{ padding: "12px 16px" }}>PAYROLL STATUS</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={4} style={{ textAlign: "center", padding: "2rem", color: "#64748b" }}>
                      Loading payroll history...
                    </td>
                  </tr>
                ) : filteredRuns.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ textAlign: "center", padding: "2.5rem", color: "#94a3b8" }}>
                      No payroll runs found.
                    </td>
                  </tr>
                ) : (
                  filteredRuns.map((r) => {
                    const isPaid = r.status === "approved" || r.status === "paid";
                    const isSettlement = r.run_type === "final_settlement";
                    const monthStr = String(r.month).padStart(2, "0");

                    return (
                      <tr
                        key={r.id}
                        onClick={() => handleViewDetail(r.id)}
                        style={{
                          borderBottom: "1px solid #f1f5f9",
                          cursor: "pointer",
                          transition: "background 0.15s ease",
                        }}
                        onMouseEnter={(e) => (e.currentTarget.style.background = "#f8fafc")}
                        onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
                      >
                        <td style={{ padding: "14px 16px", color: "#334155", fontWeight: 500 }}>
                          {/* WP40: the run's pay date; runs made before it show the approval day. */}
                          {r.pay_date
                            ? new Date(`${r.pay_date}T00:00:00`).toLocaleDateString("en-GB")
                            : r.approved_at
                              ? new Date(r.approved_at).toLocaleDateString("en-GB")
                              : "—"}
                        </td>
                        <td style={{ padding: "14px 16px", color: "#0f172a", fontWeight: 600 }}>
                          {isSettlement ? "Bulk Final Settlement Payroll" : r.run_type === "off_cycle" ? "Off-Cycle Payroll" : "Regular Payroll"}
                        </td>
                        <td style={{ padding: "14px 16px", color: "#64748b" }}>
                          01/{monthStr}/{r.year} - {daysInMonth(r.year, r.month)}/{monthStr}/{r.year}
                        </td>
                        <td style={{ padding: "14px 16px" }}>
                          <span
                            style={{
                              background: isPaid ? "#dcfce7" : "#fef3c7",
                              color: isPaid ? "#15803d" : "#b45309",
                              fontSize: "0.75rem",
                              fontWeight: 700,
                              padding: "2px 8px",
                              borderRadius: "4px",
                            }}
                          >
                            {isPaid ? "Paid" : r.status.replace("_", " ")}
                          </span>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Initiate Run Modal */}
      {showRunModal && (
        <div className="modal-backdrop" onClick={() => setShowRunModal(false)}>
          <div className="modal card" style={{ maxWidth: "460px", padding: 0 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2 style={{ fontSize: "1.1rem", fontWeight: 700, color: "#0f172a" }}>Initiate Payroll Run</h2>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => setShowRunModal(false)}
                title="Close"
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleStartRun}>
              <div className="modal-body stack gap-4">
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
                  <div className="field">
                    <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>Month</label>
                    <select
                      value={runMonth}
                      onChange={(e) => setRunMonth(Number(e.target.value))}
                      style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                    >
                      {MONTH_NAMES.map((name, idx) => (
                        <option key={idx} value={idx + 1}>
                          {name} ({idx + 1})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>Year</label>
                    <input
                      type="number"
                      value={runYear}
                      onChange={(e) => setRunYear(Number(e.target.value))}
                      style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem" }}
                      required
                    />
                  </div>
                </div>

                <div className="field">
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>Run Type</label>
                  <select
                    value={runType}
                    onChange={(e) => setRunType(e.target.value)}
                    style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                  >
                    <option value="regular">Regular Monthly Run</option>
                    <option value="off_cycle">Off-cycle Run</option>
                  </select>
                </div>
              </div>

              <div className="modal-footer">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowRunModal(false)} style={{ border: "1px solid #cbd5e1", borderRadius: "6px" }}>
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={startingRun}
                  style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "6px 16px" }}
                >
                  {startingRun ? "Running..." : "Run"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

