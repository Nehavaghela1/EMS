import { useState, useEffect, useMemo } from "react";
import {
  listPayrollRuns,
  createPayrollRun,
  getPayrollRunDetail,
  approvePayrollRun,
  deletePayrollRun,
  downloadPaymentFile,
  getStatutoryConfig,
  updateStatutoryConfig,
  sendPayrollRunPayslips,
  unlockPayrollRunAttendance,
  relockPayrollRunAttendance,
  getPayrollRunPayments,
  type SendPayslipsResponse,
  type PayrollRun,
  type PayrollRunDetail,
  type PayrollItem,
  type PayrollPaymentRecord,
} from "../api";
import { listEmployees, type Employee } from "../../hr/api";
import { getMyCompany, type CompanyResponse } from "../../identity/api";
import { useAuth } from "../../../app/auth-context";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { PayslipDocumentModal } from "../components/PayslipDocumentModal";
import { PayrunSixStepSection } from "../components/PayrunSixStepSection";
import { ReviewAllEmployeesModal } from "../components/ReviewAllEmployeesModal";
import { PayPeriodStrip, payPeriods } from "../components/PayPeriodStrip";
import { canGrant } from "../../../app/useCan";
import { useMoney } from "../../../shared/hooks/useMoney";


/** Days in a 1-based month (30 for November, 28 or 29 for February). */
function daysInMonth(year: number, month: number): number {
  return new Date(year, month, 0).getDate();
}

export function PayrollRunPage() {
  const { user } = useAuth();
  const { money, mark } = useMoney();
  // WP34: the bank-branch code (India: IFSC) only where the country has one.
  const branchLabel = user?.locale ? user.locale.branch_code_label ?? null : "Branch code";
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
  const [approving, setApproving] = useState(false);

  // Zoho Payout Gateway Setup Modal
  const [showPayoutSetupModal, setShowPayoutSetupModal] = useState(false);
  // WP34: start empty; the saved account (if any) is loaded below. Never a sample account.
  const [payoutBankName, setPayoutBankName] = useState("");
  const [payoutAccNumber, setPayoutAccNumber] = useState("");
  const [payoutIfsc, setPayoutIfsc] = useState("");
  const [payoutSaving, setPayoutSaving] = useState(false);

  // Send Payslips Modal (B6)
  const [showSendPayslipModal, setShowSendPayslipModal] = useState(false);
  const [sendPayslipSelectedIds, setSendPayslipSelectedIds] = useState<string[]>([]);
  const [sendingPayslips, setSendingPayslips] = useState(false);
  const [sendPayslipsResult, setSendPayslipsResult] = useState<SendPayslipsResponse | null>(null);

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
    fetchPayoutConfig();
  }, []);

  async function fetchPayoutConfig() {
    try {
      const cfg = await getStatutoryConfig();
      if (cfg.payout_bank_name) setPayoutBankName(cfg.payout_bank_name);
      if (cfg.payout_account_number) setPayoutAccNumber(cfg.payout_account_number);
      if (cfg.payout_ifsc_code) setPayoutIfsc(cfg.payout_ifsc_code);
    } catch {
      // Non-critical if defaults apply
    }
  }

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
    setRunPayments([]);
    setLoadingPayments(true);
    try {
      const detail = await getPayrollRunDetail(runId);
      setSelectedRunDetail(detail);
      // Fetch payments for this run
      try {
        const payments = await getPayrollRunPayments(runId);
        setRunPayments(payments);
      } catch {
        // Payments might not be recorded yet or non-critical error
        setRunPayments([]);
      }
    } catch {
      notify("Failed to load run details", "error");
    } finally {
      setLoadingDetail(false);
      setLoadingPayments(false);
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

  async function handleApproveRun(runId: string) {
    setApproving(true);
    try {
      const updatedRun = await approvePayrollRun(runId);
      notify("Payroll run approved! Payslips are now visible to employees.", "success");
      if (selectedRunDetail) {
        setSelectedRunDetail({ ...selectedRunDetail, run: updatedRun });
      }
      fetchRuns();
    } catch {
      notify("Failed to approve payroll run", "error");
    } finally {
      setApproving(false);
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


  // Navigation sub-tab in Pay Runs: "run_payroll" (Screen 1) vs "payroll_history" (Screen 2)
  const [subTab, setSubTab] = useState<"run_payroll" | "payroll_history">("run_payroll");

  // Filter in Payroll History (Screen 2): "All", "regular", "off_cycle", "final_settlement"
  const [payrollTypeFilter, setPayrollTypeFilter] = useState<string>("All");

  // Run detail internal tabs (Screen 3): "employee_summary" vs "payments"
  const [detailSubTab, setDetailSubTab] = useState<"employee_summary" | "payments">("employee_summary");
  const [employeeSearchTerm, setEmployeeSearchTerm] = useState("");
  const [selectedEmployees, setSelectedEmployees] = useState<string[]>([]);
  const [showExportMenu, setShowExportMenu] = useState(false);
  const [payslipModalItem, setPayslipModalItem] = useState<{ item: PayrollItem; empName: string } | null>(null);

  // Payment records state (Part 7)
  const [runPayments, setRunPayments] = useState<PayrollPaymentRecord[]>([]);
  const [loadingPayments, setLoadingPayments] = useState(false);

  const MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
  ];

  // Derive latest or active ready run
  const readyRun = useMemo(() => {
    return runs.find((r) => r.status === "draft" || r.status === "processing" || r.status === "pending_approval") || runs[0] || null;
  }, [runs]);

  // Filtered runs for Payroll History tab
  const filteredRuns = useMemo(() => {
    if (payrollTypeFilter === "All") return runs;
    return runs.filter((r) => r.run_type.toLowerCase() === payrollTypeFilter.toLowerCase());
  }, [runs, payrollTypeFilter]);

  // Filtered items in Run Detail View
  const filteredDetailItems = useMemo(() => {
    if (!selectedRunDetail) return [];
    if (!employeeSearchTerm.trim()) return selectedRunDetail.items;
    const term = employeeSearchTerm.toLowerCase();
    return selectedRunDetail.items.filter((it) => {
      const emp = employeeMap.get(it.employee_id);
      const name = emp ? `${emp.first_name} ${emp.last_name || ""}`.toLowerCase() : "";
      const code = emp?.employee_code?.toLowerCase() || "";
      return name.includes(term) || code.includes(term);
    });
  }, [selectedRunDetail, employeeSearchTerm, employeeMap]);

  // Calculated totals for selected run detail
  const detailTotals = useMemo(() => {
    if (!selectedRunDetail) return { gross: 0, net: 0, deductions: 0, count: 0 };
    const itemsNet = selectedRunDetail.items.reduce((sum, it) => sum + Number(it.net_salary || 0), 0);
    const gross = Number(selectedRunDetail.run.total_gross || 0);
    const net = selectedRunDetail.items.length > 0 ? itemsNet : Number(selectedRunDetail.run.total_net || 0);
    const deductions = Number(selectedRunDetail.run.total_deductions || 0);
    return {
      gross,
      net,
      deductions,
      count: selectedRunDetail.items.length,
    };
  }, [selectedRunDetail]);

  // Current pay cycle display
  const currentMonthIdx = new Date().getMonth();
  const currentMonthName = MONTH_NAMES[currentMonthIdx];
  const currentYearNum = new Date().getFullYear();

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
            {isPaid ? (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => {
                  const initialSelected = selectedRunDetail.items
                    .filter((it) => {
                      const emp = employeeMap.get(it.employee_id);
                      return emp?.email && emp.email.trim();
                    })
                    .map((it) => it.employee_id);
                  setSendPayslipSelectedIds(initialSelected);
                  setSendPayslipsResult(null);
                  setShowSendPayslipModal(true);
                }}
                style={{ background: "#ffffff", color: "#2563eb", border: "1px solid #cbd5e1", padding: "6px 14px", borderRadius: "6px", fontWeight: 600 }}
              >
                Send Payslip
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => handleApproveRun(r.id)}
                disabled={approving}
                style={{ background: "#2563eb", color: "#ffffff", border: "none", padding: "6px 14px", borderRadius: "6px", fontWeight: 600 }}
              >
                {approving ? "Approving…" : "Approve & Record Payment"}
              </button>
            )}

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

        {/* 3-Column Summary Card (Screen 3) */}
        <div
          style={{
            background: "#ffffff",
            borderRadius: "10px",
            border: "1px solid #e2e8f0",
            padding: "1.5rem",
            marginBottom: "1.5rem",
            display: "grid",
            gridTemplateColumns: "1.4fr 1fr 1.2fr",
            gap: "2rem",
            boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)",
          }}
        >
          {/* Col 1: Period, Payroll Cost & Total Net Pay */}
          <div style={{ borderRight: "1px solid #f1f5f9", paddingRight: "1.5rem" }}>
            <div style={{ fontSize: "0.78rem", color: "#64748b", fontWeight: 600, marginBottom: "0.75rem" }}>
              Period: 01/{String(r.month).padStart(2, "0")}/{r.year} - {daysInMonth(r.year, r.month)}/{String(r.month).padStart(2, "0")}/{r.year} <span style={{ color: "#94a3b8" }}>| {daysInMonth(r.year, r.month)} Base Days</span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "1rem" }}>
              <div>
                <div style={{ fontSize: "1.35rem", fontWeight: 800, color: "#0f172a" }}>
                  {money(detailTotals.gross || 0)}
                </div>
                <div style={{ fontSize: "0.72rem", textTransform: "uppercase", color: "#64748b", fontWeight: 600, letterSpacing: "0.04em", marginTop: "2px" }}>
                  Payroll Cost
                </div>
              </div>
              <div>
                <div style={{ fontSize: "1.35rem", fontWeight: 800, color: "#0f172a" }}>
                  {money(detailTotals.net || 0)}
                </div>
                <div style={{ fontSize: "0.72rem", textTransform: "uppercase", color: "#64748b", fontWeight: 600, letterSpacing: "0.04em", marginTop: "2px" }}>
                  Total Net Pay
                </div>
              </div>
            </div>
            <div style={{ marginTop: "1rem" }}>
              <button
                type="button"
                onClick={() => handleDownloadBankAdvice(r.id)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#2563eb",
                  fontSize: "0.82rem",
                  fontWeight: 600,
                  cursor: "pointer",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "6px",
                  padding: 0,
                }}
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><polyline points="8 12 12 16 16 12"/><line x1="12" y1="8" x2="12" y2="16"/></svg>
                <span>Download Bank Advice</span>
              </button>
            </div>
          </div>

          {/* Col 2: Pay Day & Employees Count */}
          <div style={{ borderRight: "1px solid #f1f5f9", paddingRight: "1.5rem", display: "flex", flexDirection: "column", justifyContent: "center", textAlign: "center" }}>
            <div style={{ fontSize: "0.72rem", textTransform: "uppercase", color: "#64748b", fontWeight: 600, letterSpacing: "0.04em", marginBottom: "4px" }}>
              Pay Day
            </div>
            <div style={{ fontSize: "1.85rem", fontWeight: 800, color: "#0f172a", lineHeight: 1 }}>
              05
            </div>
            <div style={{ fontSize: "0.74rem", textTransform: "uppercase", color: "#64748b", fontWeight: 700, marginTop: "4px" }}>
              {monthName.slice(0, 3)}, {r.year}
            </div>
            <div style={{ fontSize: "0.8rem", color: "#475569", fontWeight: 600, marginTop: "8px" }}>
              {selectedRunDetail.items.length} Employees
            </div>
          </div>

          {/* Col 3: Deductions */}
          <div>
            <div style={{ fontSize: "0.82rem", fontWeight: 700, color: "#0f172a", marginBottom: "0.75rem" }}>
              Taxes & Deductions
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem", paddingTop: "6px" }}>
              <span style={{ color: "#334155", fontWeight: 600 }}>Total Deductions</span>
              <span style={{ fontWeight: 700, color: "#0f172a" }}>{money(detailTotals.deductions)}</span>
            </div>
          </div>
        </div>

        {/* Sub-tabs below Hero (Screen 3): Employee Summary & Payment Records */}
        <div style={{ display: "flex", gap: "2rem", borderBottom: "1px solid #e2e8f0", marginBottom: "1.25rem" }}>
          {[
            { id: "employee_summary", label: "Employee Summary" },
            { id: "payments", label: `Payment Records (${runPayments?.length || 0})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setDetailSubTab(tab.id as typeof detailSubTab)}
              style={{
                background: "transparent",
                border: "none",
                padding: "0.75rem 0",
                fontSize: "0.9rem",
                fontWeight: detailSubTab === tab.id ? 700 : 500,
                color: detailSubTab === tab.id ? "#2563eb" : "#64748b",
                borderBottom: detailSubTab === tab.id ? "2.5px solid #2563eb" : "2.5px solid transparent",
                cursor: "pointer",
              }}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Tab 1 Content: Employee Summary Table (Screen 3) */}
        {detailSubTab === "employee_summary" && (
          <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "1.25rem", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
            {/* Table Control Bar */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "#0f172a" }}>
                  All Employees ▾
                </span>
                <input
                  type="text"
                  placeholder="Search Employee"
                  value={employeeSearchTerm}
                  onChange={(ev) => setEmployeeSearchTerm(ev.target.value)}
                  style={{
                    padding: "6px 12px",
                    borderRadius: "6px",
                    border: "1px solid #cbd5e1",
                    fontSize: "0.82rem",
                    width: "220px",
                  }}
                />
              </div>
            </div>

            {/* Table (Screen 3) */}
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.84rem" }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e2e8f0", color: "#64748b", fontSize: "0.72rem", textTransform: "uppercase", letterSpacing: "0.04em", textAlign: "left" }}>
                    <th style={{ padding: "10px 8px", width: "36px" }}>
                      <input
                        type="checkbox"
                        checked={selectedEmployees.length === filteredDetailItems.length && filteredDetailItems.length > 0}
                        onChange={(e) => {
                          if (e.target.checked) setSelectedEmployees(filteredDetailItems.map((x) => x.id));
                          else setSelectedEmployees([]);
                        }}
                      />
                    </th>
                    <th style={{ padding: "10px 8px" }}>EMPLOYEE NAME</th>
                    <th style={{ padding: "10px 8px", textAlign: "center" }}>PAID DAYS</th>
                    <th style={{ padding: "10px 8px", textAlign: "right" }}>NET PAY</th>
                    <th style={{ padding: "10px 8px", textAlign: "center" }}>PAYSLIP</th>
                    <th style={{ padding: "10px 8px", textAlign: "center" }}>TAX SHEET</th>
                    <th style={{ padding: "10px 8px" }}>PAYMENT MODE</th>
                    <th style={{ padding: "10px 8px" }}>PAYMENT STATUS</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredDetailItems.length === 0 ? (
                    <tr>
                      <td colSpan={8} style={{ textAlign: "center", padding: "2rem", color: "#94a3b8" }}>
                        No employees found matching filter.
                      </td>
                    </tr>
                  ) : (
                    filteredDetailItems.map((item) => {
                      const emp = employeeMap.get(item.employee_id);
                      const empName = emp ? `${emp.first_name} ${emp.last_name || ""}`.trim() : `Employee (${item.employee_id.slice(0, 6)})`;
                      const empCode = emp?.employee_code ? `(${emp.employee_code})` : "";
                      const isSelected = selectedEmployees.includes(item.id);

                      return (
                        <tr
                          key={item.id}
                          style={{
                            borderBottom: "1px solid #f1f5f9",
                            background: isSelected ? "#f8fafc" : "transparent",
                          }}
                        >
                          <td style={{ padding: "12px 8px" }}>
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={(e) => {
                                if (e.target.checked) setSelectedEmployees([...selectedEmployees, item.id]);
                                else setSelectedEmployees(selectedEmployees.filter((x) => x !== item.id));
                              }}
                            />
                          </td>
                          <td style={{ padding: "12px 8px" }}>
                            <div style={{ fontWeight: 600, color: "#0f172a" }}>
                              {empName} <span style={{ color: "#64748b", fontWeight: 400, fontSize: "0.78rem" }}>{empCode}</span>
                            </div>
                          </td>
                          <td style={{ padding: "12px 8px", textAlign: "center", color: "#475569" }}>
                            {item.working_days || "31"}
                          </td>
                          <td style={{ padding: "12px 8px", textAlign: "right", fontWeight: 700, color: "#0f172a" }}>
                            {money(Number(item.net_salary))}
                          </td>
                          <td style={{ padding: "12px 8px", textAlign: "center" }}>
                            <button
                              type="button"
                              onClick={() => setPayslipModalItem({ item, empName })}
                              style={{
                                background: "transparent",
                                border: "none",
                                color: "#2563eb",
                                fontWeight: 600,
                                cursor: "pointer",
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "4px",
                                padding: 0,
                              }}
                            >
                              <span>View</span>
                              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
                            </button>
                          </td>
                          <td style={{ padding: "12px 8px", textAlign: "center", color: "#94a3b8" }}>
                            —
                          </td>
                          <td style={{ padding: "12px 8px", color: "#475569" }}>
                            Manual Bank Transfer
                          </td>
                          <td style={{ padding: "12px 8px" }}>
                            {r.status === "paid" ? (
                              <span style={{ color: "#16a34a", fontWeight: 600, fontSize: "0.82rem" }}>Paid</span>
                            ) : (
                              <span style={{ color: "#b45309", fontWeight: 600, fontSize: "0.82rem" }}>
                                {r.status === "approved" ? "Approved, not paid yet" : "Awaiting approval"}
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Tab 2 Content: Payment Records Table (Part 7) */}
        {detailSubTab === "payments" && (
          <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "1.25rem", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
            <div className="border-b pb-3 mb-4">
              <h3 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 700, color: "#0f172a" }}>
                Disbursement & Payment Records
              </h3>
              <p className="text-muted text-xs" style={{ margin: "2px 0 0" }}>
                Itemized payment rows for this payroll run (Read-only)
              </p>
            </div>

            {loadingPayments ? (
              <div className="row p-4">
                <div className="spinner" />
                <span className="text-muted text-sm ml-2">Loading payment records...</span>
              </div>
            ) : !runPayments || runPayments.length === 0 ? (
              <div style={{ textAlign: "center", padding: "2.5rem 1rem" }}>
                <div style={{ fontSize: "2rem", marginBottom: "0.5rem" }}>💳</div>
                <h4 style={{ margin: "0 0 0.5rem" }}>No Payment Records Found</h4>
                <p className="text-muted text-sm" style={{ maxWidth: 420, margin: "0 auto" }}>
                  Payment records are generated and populated once payment lines are recorded or processed for this run.
                </p>
              </div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table className="table text-sm" style={{ width: "100%", borderCollapse: "collapse" }}>
                  <thead>
                    <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0" }}>
                      <th style={{ padding: "10px 12px", textAlign: "left", fontSize: "0.78rem", fontWeight: 700, color: "#475569" }}>
                        Employee
                      </th>
                      <th style={{ padding: "10px 12px", textAlign: "right", fontSize: "0.78rem", fontWeight: 700, color: "#475569" }}>
                        Net Amount ({mark})
                      </th>
                      <th style={{ padding: "10px 12px", textAlign: "center", fontSize: "0.78rem", fontWeight: 700, color: "#475569" }}>
                        Payment Status
                      </th>
                      <th style={{ padding: "10px 12px", textAlign: "left", fontSize: "0.78rem", fontWeight: 700, color: "#475569" }}>
                        Bank Reference
                      </th>
                      <th style={{ padding: "10px 12px", textAlign: "left", fontSize: "0.78rem", fontWeight: 700, color: "#475569" }}>
                        Payment Date
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {runPayments.map((pay) => (
                      <tr key={pay.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                        <td style={{ padding: "12px" }}>
                          <div style={{ fontWeight: 600, color: "#0f172a" }}>{pay.employee_name}</div>
                          <div className="text-muted text-xs">{pay.employee_code}</div>
                        </td>
                        <td style={{ padding: "12px", textAlign: "right", fontWeight: 700, color: "#0f172a" }}>
                          {money(Number(pay.amount))}
                        </td>
                        <td style={{ padding: "12px", textAlign: "center" }}>
                          <span
                            className="badge"
                            style={{
                              padding: "2px 8px",
                              borderRadius: "4px",
                              fontSize: "0.75rem",
                              fontWeight: 600,
                              textTransform: "capitalize",
                              backgroundColor:
                                pay.status.toLowerCase() === "paid"
                                  ? "#dcfce7"
                                  : pay.status.toLowerCase() === "failed"
                                  ? "#fee2e2"
                                  : "#fef3c7",
                              color:
                                pay.status.toLowerCase() === "paid"
                                  ? "#15803d"
                                  : pay.status.toLowerCase() === "failed"
                                  ? "#b91c1c"
                                  : "#b45309",
                            }}
                          >
                            {pay.status}
                          </span>
                        </td>
                        <td style={{ padding: "12px", color: pay.bank_reference ? "#0f172a" : "#94a3b8", fontFamily: pay.bank_reference ? "monospace" : "inherit" }}>
                          {pay.bank_reference || "—"}
                        </td>
                        <td style={{ padding: "12px", color: pay.paid_on ? "#0f172a" : "#94a3b8" }}>
                          {pay.paid_on || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* Zoho Standard Payslip Document Viewer Modal */}
        {payslipModalItem && (
          <PayslipDocumentModal
            isOpen={Boolean(payslipModalItem)}
            onClose={() => setPayslipModalItem(null)}
            item={payslipModalItem.item}
            employee={employeeMap.get(payslipModalItem.item.employee_id)}
            company={company}
            monthName={monthName}
            year={r.year}
          />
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

        {/* Send Payslips Modal (B6) */}
        {showSendPayslipModal && (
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
                maxWidth: "600px",
                boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
                overflow: "hidden",
              }}
            >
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
                  Send Payslips via Email
                </h3>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  onClick={() => setShowSendPayslipModal(false)}
                  style={{ border: "none", background: "transparent", fontSize: "1.2rem", cursor: "pointer", color: "#64748b" }}
                >
                  ✕
                </button>
              </div>

              <div style={{ padding: "1.5rem", maxHeight: "65vh", overflowY: "auto" }}>
                {sendPayslipsResult ? (
                  <div>
                    {sendPayslipsResult.delivery === "console" && (
                      <div
                        role="alert"
                        style={{
                          padding: "12px 16px",
                          borderRadius: "8px",
                          background: "#fffbeb",
                          border: "1px solid #fef3c7",
                          color: "#b45309",
                          fontSize: "0.88rem",
                          marginBottom: "16px",
                        }}
                      >
                        <strong>Notice:</strong> The email backend is configured to <code>console</code>. Emails were logged to server output rather than dispatched to inboxes.
                      </div>
                    )}

                    <div style={{ marginBottom: "16px", fontSize: "0.92rem", color: "#334155" }}>
                      <strong>Summary:</strong> Queued {sendPayslipsResult.queued_count} payslip(s), skipped {sendPayslipsResult.skipped_count}.
                    </div>

                    {sendPayslipsResult.skipped_count > 0 && (
                      <div style={{ marginTop: "12px" }}>
                        <div style={{ fontSize: "0.84rem", fontWeight: 600, color: "#64748b", textTransform: "uppercase", marginBottom: "8px" }}>
                          Skipped Employees
                        </div>
                        <div style={{ border: "1px solid #e2e8f0", borderRadius: "8px", overflow: "hidden" }}>
                          {sendPayslipsResult.recipients
                            .filter((res) => res.status === "skipped")
                            .map((res) => {
                              const emp = employeeMap.get(res.employee_id);
                              return (
                                <div
                                  key={res.employee_id}
                                  style={{
                                    display: "flex",
                                    justifyContent: "space-between",
                                    padding: "8px 12px",
                                    fontSize: "0.84rem",
                                    borderBottom: "1px solid #f1f5f9",
                                    background: "#f8fafc",
                                  }}
                                >
                                  <div>
                                    <span style={{ fontWeight: 600, color: "#0f172a" }}>
                                      {emp ? `${emp.first_name} ${emp.last_name || ""}`.trim() : res.employee_id}
                                    </span>
                                    {emp && <span style={{ color: "#64748b", marginLeft: "6px" }}>({emp.employee_code})</span>}
                                  </div>
                                  <span style={{ color: "#ef4444", fontWeight: 500 }}>{res.reason}</span>
                                </div>
                              );
                            })}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "12px" }}>
                      <span style={{ fontSize: "0.88rem", fontWeight: 600, color: "#334155" }}>
                        Send to {sendPayslipSelectedIds.length} of {selectedRunDetail.items.length} employees
                      </span>
                      <button
                        type="button"
                        className="btn btn-xs btn-ghost"
                        style={{ fontSize: "0.8rem", color: "#2563eb", background: "none", border: "none", cursor: "pointer" }}
                        onClick={() => {
                          const selectable = selectedRunDetail.items
                            .filter((it) => {
                              const emp = employeeMap.get(it.employee_id);
                              return emp?.email && emp.email.trim();
                            })
                            .map((it) => it.employee_id);
                          if (sendPayslipSelectedIds.length === selectable.length) {
                            setSendPayslipSelectedIds([]);
                          } else {
                            setSendPayslipSelectedIds(selectable);
                          }
                        }}
                      >
                        {sendPayslipSelectedIds.length === selectedRunDetail.items.filter((it) => {
                          const emp = employeeMap.get(it.employee_id);
                          return emp?.email && emp.email.trim();
                        }).length ? "Deselect All" : "Select All"}
                      </button>
                    </div>

                    <div style={{ border: "1px solid #e2e8f0", borderRadius: "8px", maxHeight: "300px", overflowY: "auto" }}>
                      {selectedRunDetail.items.map((it) => {
                        const emp = employeeMap.get(it.employee_id);
                        const hasEmail = Boolean(emp?.email && emp.email.trim());
                        const isSelected = sendPayslipSelectedIds.includes(it.employee_id);

                        return (
                          <div
                            key={it.id}
                            style={{
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "space-between",
                              padding: "10px 12px",
                              borderBottom: "1px solid #f1f5f9",
                              opacity: hasEmail ? 1 : 0.6,
                              background: isSelected ? "#f0f9ff" : "transparent",
                            }}
                          >
                            <label style={{ display: "flex", alignItems: "center", gap: "10px", cursor: hasEmail ? "pointer" : "not-allowed", flex: 1, margin: 0 }}>
                              <input
                                type="checkbox"
                                checked={isSelected}
                                disabled={!hasEmail}
                                onChange={(e) => {
                                  if (e.target.checked) {
                                    setSendPayslipSelectedIds((prev) => [...prev, it.employee_id]);
                                  } else {
                                    setSendPayslipSelectedIds((prev) => prev.filter((id) => id !== it.employee_id));
                                  }
                                }}
                              />
                              <div>
                                <div style={{ fontWeight: 600, fontSize: "0.88rem", color: "#0f172a" }}>
                                  {emp ? `${emp.first_name} ${emp.last_name || ""}`.trim() : it.employee_id}
                                  {emp && <span style={{ color: "#64748b", fontWeight: 400, marginLeft: "6px" }}>({emp.employee_code})</span>}
                                </div>
                                <div style={{ fontSize: "0.78rem", color: hasEmail ? "#64748b" : "#ef4444" }}>
                                  {hasEmail ? emp?.email : "No email address on file"}
                                </div>
                              </div>
                            </label>

                            <div style={{ textAlign: "right", fontSize: "0.85rem", fontWeight: 600, color: "#334155" }}>
                              {money(Number(it.net_salary || 0))}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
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
                {sendPayslipsResult ? (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => setShowSendPayslipModal(false)}
                    style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "6px 18px", fontWeight: 600 }}
                  >
                    Done
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => setShowSendPayslipModal(false)}
                      style={{ border: "1px solid #cbd5e1", borderRadius: "6px" }}
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={sendingPayslips || sendPayslipSelectedIds.length === 0}
                      onClick={async () => {
                        setSendingPayslips(true);
                        try {
                          const result = await sendPayrollRunPayslips(
                            selectedRunDetail.run.id,
                            sendPayslipSelectedIds
                          );
                          setSendPayslipsResult(result);
                        } catch (err) {
                          notify(parseApiError(err).message, "error");
                        } finally {
                          setSendingPayslips(false);
                        }
                      }}
                      style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "6px 18px", fontWeight: 600 }}
                    >
                      {sendingPayslips ? "Sending…" : `Send to ${sendPayslipSelectedIds.length} of ${selectedRunDetail.items.length}`}
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        )}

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

  // MAIN PAGE VIEW (Screens 1 & 2)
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
      {/* Top Segmented Navigation: Run Payroll | Payroll History (Screens 1 & 2) */}
      <div style={{ display: "flex", gap: "2rem", borderBottom: "1px solid #e2e8f0", marginBottom: "1.5rem" }}>
        <button
          type="button"
          onClick={() => setSubTab("run_payroll")}
          style={{
            background: "transparent",
            border: "none",
            padding: "0.75rem 0",
            fontSize: "0.95rem",
            fontWeight: subTab === "run_payroll" ? 700 : 500,
            color: subTab === "run_payroll" ? "#2563eb" : "#475569",
            borderBottom: subTab === "run_payroll" ? "2.5px solid #2563eb" : "2.5px solid transparent",
            cursor: "pointer",
          }}
        >
          Run Payroll
        </button>
        <button
          type="button"
          onClick={() => setSubTab("payroll_history")}
          style={{
            background: "transparent",
            border: "none",
            padding: "0.75rem 0",
            fontSize: "0.95rem",
            fontWeight: subTab === "payroll_history" ? 700 : 500,
            color: subTab === "payroll_history" ? "#2563eb" : "#475569",
            borderBottom: subTab === "payroll_history" ? "2.5px solid #2563eb" : "2.5px solid transparent",
            cursor: "pointer",
          }}
        >
          Payroll History
        </button>
      </div>

      {/* VIEW 1: RUN PAYROLL TAB (Screen 1) */}
      {subTab === "run_payroll" && (
        <div style={{ width: "100%" }}>
          {/* Zoho Payouts Orange Soft Banner (Screen 1) */}
          <div
            style={{
              background: "#fffaf0",
              border: "1px solid #fed7aa",
              borderRadius: "8px",
              padding: "0.75rem 1rem",
              fontSize: "0.84rem",
              color: "#9a3412",
              display: "flex",
              alignItems: "center",
              gap: "8px",
              marginBottom: "1.5rem",
            }}
          >
            <span style={{ color: "#ea580c", fontSize: "1rem" }}>✨</span>
            <span>
              Pay salaries from any bank account without switching to your bank portal using Direct Banking Payouts.{" "}
              <button
                type="button"
                onClick={() => setShowPayoutSetupModal(true)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#2563eb",
                  fontWeight: 600,
                  textDecoration: "underline",
                  cursor: "pointer",
                  padding: 0,
                  fontSize: "inherit",
                }}
              >
                Setup Payout
              </button>
            </span>
          </div>

          {/* Process Pay Run Card (Screen 1) */}
          <div
            style={{
              background: "#ffffff",
              border: "1px solid #e2e8f0",
              borderRadius: "12px",
              padding: "2rem",
              boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)",
            }}
          >
            {/* Header: Title + READY badge */}
            <div style={{ display: "flex", alignItems: "center", gap: "10px", marginBottom: "1.5rem" }}>
              <h2 style={{ fontSize: "1.15rem", fontWeight: 700, color: "#0f172a", margin: 0 }}>
                Process Pay Run for {readyRun ? `${MONTH_NAMES[readyRun.month - 1]} ${readyRun.year}` : `${currentMonthName} ${currentYearNum}`}
              </h2>
              <span
                style={{
                  background: "#e0e7ff",
                  color: "#3730a3",
                  fontSize: "0.72rem",
                  fontWeight: 700,
                  letterSpacing: "0.05em",
                  padding: "2px 8px",
                  borderRadius: "4px",
                  textTransform: "uppercase",
                }}
              >
                {/* An approved or paid month is not "ready" to process again (BUG-043). */}
                {readyRun && ["approved", "paid"].includes(readyRun.status) ? readyRun.status : "READY"}
              </span>
            </div>

            {/* 3 Metric Columns & Action Button */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1.5rem" }}>
              <div style={{ display: "flex", gap: "3.5rem" }}>
                <div>
                  <div style={{ fontSize: "0.75rem", color: "#64748b", textTransform: "uppercase", fontWeight: 600, marginBottom: "4px" }}>
                    Employees' Net Pay
                  </div>
                  <div style={{ fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>
                    {readyRun && readyRun.total_net ? `${money(Number(readyRun.total_net), "auto")}` : "YET TO PROCESS"}
                  </div>
                </div>

                <div>
                  <div style={{ fontSize: "0.75rem", color: "#64748b", textTransform: "uppercase", fontWeight: 600, marginBottom: "4px" }}>
                    Pay Day (company default)
                  </div>
                  <div style={{ fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>
                    05/{String(readyRun ? readyRun.month : currentMonthIdx + 1).padStart(2, "0")}/{readyRun ? readyRun.year : currentYearNum}
                  </div>
                </div>

                <div>
                  <div style={{ fontSize: "0.75rem", color: "#64748b", textTransform: "uppercase", fontWeight: 600, marginBottom: "4px" }}>
                    No. of Employees
                  </div>
                  <div style={{ fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>
                    {readyRun?.total_employees || employees.length || 9}
                  </div>
                </div>
              </div>

              {/* Blue Zoho Button */}
              <div>
                {readyRun ? (
                  <button
                    type="button"
                    onClick={() => handleViewDetail(readyRun.id)}
                    style={{
                      background: "#2563eb",
                      color: "#ffffff",
                      border: "none",
                      padding: "0.6rem 1.4rem",
                      borderRadius: "6px",
                      fontWeight: 600,
                      fontSize: "0.88rem",
                      cursor: "pointer",
                      boxShadow: "0 1px 2px rgba(37, 99, 235, 0.2)",
                    }}
                  >
                    View & Process Pay Run
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setShowRunModal(true)}
                    style={{
                      background: "#2563eb",
                      color: "#ffffff",
                      border: "none",
                      padding: "0.6rem 1.4rem",
                      borderRadius: "6px",
                      fontWeight: 600,
                      fontSize: "0.88rem",
                      cursor: "pointer",
                      boxShadow: "0 1px 2px rgba(37, 99, 235, 0.2)",
                    }}
                  >
                    Create Pay Run
                  </button>
                )}
              </div>
            </div>

            {/* Bottom info note */}
            <div style={{ marginTop: "1.75rem", paddingTop: "1rem", borderTop: "1px solid #f1f5f9", display: "flex", alignItems: "center", gap: "6px", color: "#64748b", fontSize: "0.8rem" }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>
              <span>Please process and approve this pay run before 05/{String(readyRun ? readyRun.month : currentMonthIdx + 1).padStart(2, "0")}/{readyRun ? readyRun.year : currentYearNum}</span>
            </div>
          </div>
        </div>
      )}

      {/* VIEW 2: PAYROLL HISTORY TAB (Screen 2) */}
      {subTab === "payroll_history" && (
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
      )}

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

      {/* Zoho Payouts Direct Banking Gateway Modal */}
      {showPayoutSetupModal && (
        <div className="modal-backdrop" onClick={() => setShowPayoutSetupModal(false)}>
          <div
            className="modal card"
            style={{ maxWidth: "520px", padding: 0, borderRadius: "12px", overflow: "hidden" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                background: "linear-gradient(135deg, #1e293b 0%, #0f172a 100%)",
                padding: "1.25rem 1.5rem",
                color: "#ffffff",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
              }}
            >
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                  <span style={{ fontSize: "1.2rem" }}>✨</span>
                  <h2 style={{ fontSize: "1.1rem", fontWeight: 700, margin: 0, color: "#ffffff" }}>
                    Direct Banking Payout & Gateway
                  </h2>
                </div>
                <p style={{ margin: "4px 0 0", fontSize: "0.78rem", color: "#94a3b8" }}>
                  Automate salary disbursements directly from your corporate bank account
                </p>
              </div>
              <button
                type="button"
                className="modal-close-btn"
                style={{ color: "#ffffff", opacity: 0.8 }}
                onClick={() => setShowPayoutSetupModal(false)}
              >
                ✕
              </button>
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                setPayoutSaving(true);
                try {
                  await updateStatutoryConfig({
                    payout_bank_name: payoutBankName,
                    payout_account_number: payoutAccNumber,
                    payout_ifsc_code: branchLabel ? payoutIfsc : null,
                    payout_enabled: true,
                  });
                  setShowPayoutSetupModal(false);
                  notify("Corporate Payout Gateway configured & persisted successfully!", "success");
                } catch (err) {
                  notify(parseApiError(err).message || "Failed to save payout configuration", "error");
                } finally {
                  setPayoutSaving(false);
                }
              }}
            >
              <div className="modal-body stack gap-4" style={{ padding: "1.5rem" }}>
                <div
                  style={{
                    background: "#f0fdf4",
                    border: "1px solid #bbf7d0",
                    borderRadius: "8px",
                    padding: "0.75rem 1rem",
                    fontSize: "0.82rem",
                    color: "#166534",
                    display: "flex",
                    alignItems: "center",
                    gap: "8px",
                  }}
                >
                  <span>🔒</span>
                  <span>The account number is encrypted when saved and shown masked afterwards.</span>
                </div>

                <div className="field">
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>
                    Corporate Disbursement Bank
                  </label>
                  <input
                    type="text"
                    value={payoutBankName}
                    onChange={(e) => setPayoutBankName(e.target.value)}
                    placeholder="Bank name"
                    style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                    required
                  />
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1.4fr 1fr", gap: "12px" }}>
                  <div className="field">
                    <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>
                      Corporate Account Number
                    </label>
                    <input
                      type="text"
                      value={payoutAccNumber}
                      onChange={(e) => setPayoutAccNumber(e.target.value)}
                      placeholder={branchLabel ? "Account number" : "IBAN"}
                      style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem" }}
                      required
                    />
                  </div>
                  {branchLabel && (
                  <div className="field">
                    <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>
                      {branchLabel}
                    </label>
                    <input
                      type="text"
                      value={payoutIfsc}
                      onChange={(e) => setPayoutIfsc(e.target.value.toUpperCase())}
                      style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", textTransform: "uppercase" }}
                      required
                    />
                  </div>
                  )}
                </div>

                <div className="field">
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", marginBottom: "4px", display: "block" }}>
                    Disbursement Approval Workflow
                  </label>
                  <div style={{ fontSize: "0.82rem", color: "#475569", background: "#f8fafc", padding: "10px", borderRadius: "6px", border: "1px solid #e2e8f0" }}>
                    ✓ <strong>Maker-Checker Policy:</strong> HR compiles monthly runs &rarr; Owner / Finance Controller authorizes fund release via OTP.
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
                  onClick={() => setShowPayoutSetupModal(false)}
                  style={{ border: "1px solid #cbd5e1", borderRadius: "6px" }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={payoutSaving}
                  style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "6px 18px", fontWeight: 600 }}
                >
                  {payoutSaving ? "Saving Gateway..." : "Save & Enable Gateway"}
                </button>
              </div>
            </form>
          </div>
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
    </div>
  );
}

