import { useState, useEffect, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { usePagination } from "../../../shared/hooks/usePagination";
import { ListHeader } from "../../../shared/components/ListHeader";
import { BulkActionsBar } from "../../../shared/components/BulkActionsBar";
import { loadEveryPage, useListView } from "../../../shared/components/useListView";
import { Button, Select } from "../../../shared/ui";
import { useDebounce } from "../../../shared/hooks/useDebounce";
import { useToast } from "../../../app/toast-context";
import { useCan } from "../../../app/useCan";
import { parseApiError } from "../../../shared/api/errors";
import {
  listDepartments,
  listEmployees,
  bulkDeactivateEmployees,
  bulkReactivateEmployees,
  bulkResendInviteEmployees,
  requestEmployeeExport,
  getJobStatus,
  downloadEmployeeExport,
  type Employee,
  type BulkActionResponse,
  type EmployeeExportRequestParams,
  type ListEmployeesParams,
} from "../api";
import { updateUserRole } from "../../identity/api";

export function EmployeeListPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const canCreate = useCan("hr.employees", "operate", "company");
  const canExportFile = useCan("hr.employee_export", "operate", "team");
  const { page, limit, setPage } = usePagination();
  const [q, setQ] = useState(searchParams.get("q") || "");
  const debouncedQ = useDebounce(q);
  const [departmentId, setDepartmentId] = useState(searchParams.get("department_id") || "");
  // A people count elsewhere (designations, grades, employment types) opens this list
  // filtered through the same endpoint (PeopleCountLink).
  const designationId = searchParams.get("designation_id") || "";
  const gradeId = searchParams.get("grade_id") || "";
  const employmentTypeId = searchParams.get("employment_type_id") || "";
  const countFilter = designationId || gradeId || employmentTypeId;
  const [roleFilter, setRoleFilter] = useState(""); // "" | "owner" | "hr_admin" | "employee"
  const [sort, setSort] = useState<string | null>(null);
  // Employee status is a server filter (was a client-side "view" over one page).
  const [statusFilter, setStatusFilter] = useState<"active" | "inactive" | "all">("active");

  // Role promotion / revoke confirmation state
  const [roleConfirm, setRoleConfirm] = useState<{ emp: Employee; action: "promote" | "demote" } | null>(null);
  const [roleChanging, setRoleChanging] = useState(false);

  useEffect(() => {
    const urlQ = searchParams.get("q");
    if (urlQ !== null) {
      setQ(urlQ);
    }
  }, [searchParams]);

  const departmentsQuery = useQuery({
    queryKey: ["departments", "all-for-filter"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
  });

  // The server filters, shared by the page query, the list Export (every page) and the
  // import-file export job.
  const serverFilters: EmployeeExportRequestParams = {
    q: debouncedQ || undefined,
    department_id: departmentId || undefined,
    designation_id: designationId || undefined,
    grade_id: gradeId || undefined,
    employment_type_id: employmentTypeId || undefined,
    role: roleFilter || undefined,
    is_active: statusFilter === "all" ? undefined : statusFilter === "active",
  };
  const filters: ListEmployeesParams = { ...serverFilters, sort: sort ?? undefined };

  const employeesQuery = useQuery({
    queryKey: ["employees", { ...filters, page, limit }],
    queryFn: () => listEmployees({ ...filters, page, limit }),
    placeholderData: (prev) => prev,
  });

  const { notify } = useToast();

  const queryClient = useQueryClient();

  async function handleRoleChange() {
    if (!roleConfirm?.emp.user_id) {
      notify("Employee has no linked user account.", "error");
      return;
    }
    setRoleChanging(true);
    const newRole = roleConfirm.action === "promote" ? "hr_admin" : "employee";
    const name = `${roleConfirm.emp.first_name} ${roleConfirm.emp.last_name ?? ""}`;
    try {
      await updateUserRole(roleConfirm.emp.user_id, newRole);
      await queryClient.invalidateQueries({ queryKey: ["employees"] });
      notify(
        roleConfirm.action === "promote"
          ? `${name} promoted to HR Admin.`
          : `${name} demoted to Employee.`,
        "success"
      );
      setRoleConfirm(null);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    } finally {
      setRoleChanging(false);
    }
  }

  // Consistent Zoho-style pastel initial avatar colors
  function getZohoAvatarColor(name: string) {
    const palettes = [
      { bg: "#ffedd5", text: "#c2410c", border: "#fed7aa" }, // Peach / orange
      { bg: "#ede9fe", text: "#6d28d9", border: "#ddd6fe" }, // Lavender / purple
      { bg: "#fee2e2", text: "#b91c1c", border: "#fecaca" }, // Coral / red
      { bg: "#dcfce7", text: "#15803d", border: "#bbf7d0" }, // Mint / green
      { bg: "#e0f2fe", text: "#0369a1", border: "#bae6fd" }, // Sky blue
      { bg: "#fef3c7", text: "#b45309", border: "#fde68a" }, // Amber
      { bg: "#fce7f3", text: "#be185d", border: "#fbcfe8" }, // Pink
    ];
    let hash = 0;
    for (let i = 0; i < name.length; i++) {
      hash = name.charCodeAt(i) + ((hash << 5) - hash);
    }
    const idx = Math.abs(hash) % palettes.length;
    return palettes[idx];
  }

  // Bulk actions breakdown modal state
  const [bulkResults, setBulkResults] = useState<{
    actionTitle: string;
    result: BulkActionResponse;
  } | null>(null);

  // Export progress modal state
  const [exportState, setExportState] = useState<{
    loading: boolean;
    jobId: string | null;
    status: string;
    error: string | null;
  }>({ loading: false, jobId: null, status: "", error: null });
  const exportCancelledRef = useRef(false);
  const exportStartedAtRef = useRef(0);
  const [exportSlow, setExportSlow] = useState(false);

  // After 20 seconds still queued, warn that the worker may be down (BUG-104).
  useEffect(() => {
    if (!exportState.loading) {
      setExportSlow(false);
      return;
    }
    const remaining = Math.max(0, 20000 - (Date.now() - exportStartedAtRef.current));
    const timer = setTimeout(() => setExportSlow(true), remaining);
    return () => clearTimeout(timer);
  }, [exportState.loading]);

  // Bulk actions (F5 & F6). The shared bar caps each run at 100 (F-2) and asks first;
  // the results modal is the outcome of every run.
  async function runBulk(
    actionTitle: string,
    action: (ids: string[]) => Promise<BulkActionResponse>,
    rows: Employee[],
  ) {
    const res = await action(rows.map((e) => e.id));
    setBulkResults({ actionTitle, result: res });
    await queryClient.invalidateQueries({ queryKey: ["employees"] });
  }

  // The import-file export (F7): a server job that writes the re-importable employee
  // file (the import template's columns), polled and downloaded when ready. It is a
  // different file from the list header's Export, which is the view as on screen.
  async function handleExportEmployees(employeeIds?: string[]) {
    setExportState({ loading: true, jobId: null, status: "REQUESTING", error: null });

    try {
      const exportParams: EmployeeExportRequestParams = { ...serverFilters, employee_ids: employeeIds };

      const { job_id } = await requestEmployeeExport(exportParams);
      exportCancelledRef.current = false;
      exportStartedAtRef.current = Date.now();
      setExportState({ loading: true, jobId: job_id, status: "queued", error: null });

      // F-3: Poll every 2 seconds, give up after 2 minutes (60 attempts * 2000ms = 120s)
      let attempts = 0;
      const maxAttempts = 60; // 60 * 2000ms = 120s (2 minutes)
      const pollInterval = 2000;

      const poll = async () => {
        if (exportCancelledRef.current) return;
        try {
          attempts++;
          const statusRes = await getJobStatus(job_id);
          if (exportCancelledRef.current) return;
          setExportState({ loading: true, jobId: job_id, status: statusRes.status, error: statusRes.error || null });

          if (statusRes.status === "success") {
            const fileName = (statusRes.result as { file_name?: string } | undefined)?.file_name || `employees_export_${new Date().toISOString().slice(0, 10)}.csv`;
            await downloadEmployeeExport(job_id, fileName);
            notify(`Export downloaded successfully (${(statusRes.result as { row_count?: number } | undefined)?.row_count ?? "all"} records).`, "success");
            setExportState({ loading: false, jobId: null, status: "", error: null });
          } else if (statusRes.status === "failure") {
            const errMsg = statusRes.error || "Export generation failed.";
            setExportState({ loading: false, jobId: null, status: "", error: errMsg });
            notify(errMsg, "error");
          } else if (attempts < maxAttempts) {
            setTimeout(poll, pollInterval);
          } else {
            setExportState({ loading: false, jobId: null, status: "", error: "Export timed out after 2 minutes. Please try again." });
            notify("Export timed out after 2 minutes. Please try again.", "error");
          }
        } catch (pollErr) {
          const parsed = parseApiError(pollErr);
          setExportState({ loading: false, jobId: null, status: "", error: parsed.message });
          notify(parsed.message || "Failed polling export status.", "error");
        }
      };

      // Poll immediately for instant resolution if task already completed, then recurring interval
      await poll();
    } catch (err) {
      const parsed = parseApiError(err);
      setExportState({ loading: false, jobId: null, status: "", error: parsed.message });
      notify(parsed.message || "Failed to start export.", "error");
    }
  }

  function handleCancelExport() {
    // Stops polling and closes the dialog; the job itself may still finish later.
    exportCancelledRef.current = true;
    setExportState({ loading: false, jobId: null, status: "", error: null });
    notify("Export cancelled. You can start it again at any time.", "info");
  }

  const columns: DataTableColumn<Employee>[] = [
    {
      key: "employee_name",
      label: "EMPLOYEE NAME",
      sortable: true,
      render: (e) => {
        const fullName = `${e.first_name}${e.last_name ? " " + e.last_name : ""}`;
        const avatarColor = getZohoAvatarColor(fullName);
        const initial = e.first_name ? e.first_name.charAt(0).toUpperCase() : "E";

        return (
          <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
            {/* Pastel circular initial avatar */}
            <div
              style={{
                width: "36px",
                height: "36px",
                borderRadius: "50%",
                backgroundColor: avatarColor.bg,
                color: avatarColor.text,
                border: `1px solid ${avatarColor.border}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontWeight: 600,
                fontSize: "14px",
                flexShrink: 0,
              }}
            >
              {initial}
            </div>

            {/* Two-line: Name - Code on line 1, Designation on line 2 */}
            <div style={{ display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                <span
                  style={{
                    fontWeight: 600,
                    fontSize: "0.875rem",
                    color: "#2563eb",
                    cursor: "pointer",
                  }}
                  title="View Profile"
                >
                  {fullName} - {e.employee_code}
                </span>

                {e.system_role === "owner" && (
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "3px",
                      padding: "1px 6px",
                      borderRadius: "12px",
                      fontSize: "0.65rem",
                      fontWeight: 700,
                      background: "#fffbeb",
                      color: "#b45309",
                      border: "1px solid #fcd34d",
                    }}
                    title="Workspace Owner"
                  >
                    👑 Owner
                  </span>
                )}
                {e.system_role === "hr_admin" && (
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "3px",
                      padding: "1px 6px",
                      borderRadius: "12px",
                      fontSize: "0.65rem",
                      fontWeight: 700,
                      background: "#f5f3ff",
                      color: "#6d28d9",
                      border: "1px solid #ddd6fe",
                    }}
                    title="HR Admin"
                  >
                    🛡️ HR Admin
                  </span>
                )}
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "0.78rem", color: "#64748b" }}>
                <span>{e.position || "Staff"}</span>
              </div>
            </div>
          </div>
        );
      },
    },
    {
      key: "email",
      label: "WORK EMAIL",
      render: (e) => (
        <span style={{ color: "#334155", fontSize: "0.84rem" }}>{e.email}</span>
      ),
    },
    {
      key: "department",
      label: "DEPARTMENT",
      render: (e) => (
        <span style={{ color: "#475569", fontSize: "0.84rem" }}>
          {departmentsQuery.data?.items.find((d) => d.id === e.department_id)?.name || "Unassigned"}
        </span>
      ),
    },
    {
      key: "is_active",
      label: "EMPLOYEE STATUS",
      render: (e) => (
        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            padding: "2px 8px",
            borderRadius: "4px",
            fontSize: "0.75rem",
            fontWeight: 600,
            background: e.is_active ? "#ecfdf5" : "#f1f5f9",
            color: e.is_active ? "#15803d" : "#64748b",
            border: `1px solid ${e.is_active ? "#bbf7d0" : "#cbd5e1"}`,
          }}
        >
          {e.is_active ? "Active" : "Inactive"}
        </span>
      ),
    },
  ];

  const list = useListView({
    entity: "employees",
    columns,
    rows: employeesQuery.data?.items,
    rowKey: (e: Employee) => e.id,
    loadAllRows: () => loadEveryPage((p, size) => listEmployees({ ...filters, page: p, limit: size })),
  });
  const bulkPermission = { key: "hr.employees", level: "operate", scope: "company" } as const;

  return (
    <div style={{ background: "#ffffff", borderRadius: "8px", border: "1px solid #e2e8f0", padding: "20px" }}>
      <div style={{ display: "flex", gap: "10px", marginBottom: "16px", flexWrap: "wrap", alignItems: "center" }}>
        <div style={{ position: "relative", flex: 1, minWidth: "220px", maxWidth: "340px" }}>
          <input
            placeholder="Search in Employee…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            style={{
              paddingLeft: "32px",
              height: "36px",
              borderRadius: "6px",
              fontSize: "0.85rem",
              background: "#f8fafc",
              border: "1px solid #e2e8f0",
            }}
          />
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="#94a3b8"
            strokeWidth="2"
            style={{ position: "absolute", left: "10px", top: "50%", transform: "translateY(-50%)" }}
          >
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
          </svg>
        </div>

        {(
          <select
            value={departmentId}
            onChange={(e) => {
              setDepartmentId(e.target.value);
              setPage(1);
            }}
            style={{
              height: "36px",
              borderRadius: "6px",
              border: "1px solid #e2e8f0",
              fontSize: "0.84rem",
              padding: "0 10px",
              minWidth: "160px",
              background: "#f8fafc",
            }}
          >
            <option value="">All Departments</option>
            {departmentsQuery.data?.items.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        )}


        <select
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(e.target.value);
            setPage(1);
          }}
          style={{
            height: "36px",
            borderRadius: "6px",
            border: "1px solid #e2e8f0",
            fontSize: "0.84rem",
            padding: "0 10px",
            background: "#f8fafc",
          }}
        >
          <option value="">All Roles</option>
          <option value="owner">👑 Owner</option>
          <option value="hr_admin">🛡️ HR Admin</option>
          <option value="employee">Employee</option>
        </select>
        <Select
          aria-label="Employee status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as "active" | "inactive" | "all");
            setPage(1);
          }}
          className="w-48"
        >
          <option value="active">Active employees</option>
          <option value="inactive">Exited employees</option>
          <option value="all">All employees</option>
        </Select>
      </div>

      {countFilter && (
        <p className="text-muted" style={{ margin: "0 0 0.5rem" }}>
          Showing the people behind the count you opened.{" "}
          <button type="button" className="btn btn-sm" onClick={() => navigate("/employees")}>
            Show everyone
          </button>
        </p>
      )}
      <ListHeader
        list={list}
        actions={
          <>
            {canExportFile && (
              <Button
                size="sm"
                variant="secondary"
                disabled={exportState.loading}
                title="The employee file in the import template's columns, to edit and import back"
                onClick={() => void handleExportEmployees()}
              >
                {exportState.loading ? "Exporting…" : "Export import file"}
              </Button>
            )}
            {canCreate && (
              <Button size="sm" variant="primary" onClick={() => navigate("/employees/new")}>
                + Add
              </Button>
            )}
          </>
        }
      />
      <BulkActionsBar<Employee>
        list={list}
        noun={{ one: "employee", many: "employees" }}
        actions={[
          {
            id: "deactivate",
            label: "Deactivate",
            permission: bulkPermission,
            danger: true,
            max: 100,
            confirm: (n) => `Deactivate ${n} ${n === 1 ? "employee" : "employees"}? They can no longer sign in.`,
            run: (rows) => runBulk("Bulk Deactivate", bulkDeactivateEmployees, rows),
          },
          {
            id: "reactivate",
            label: "Reactivate",
            permission: bulkPermission,
            max: 100,
            confirm: (n) => `Reactivate ${n} ${n === 1 ? "employee" : "employees"}?`,
            run: (rows) => runBulk("Bulk Reactivate", bulkReactivateEmployees, rows),
          },
          {
            id: "resend",
            label: "Resend invites",
            permission: bulkPermission,
            max: 100,
            confirm: (n) => `Resend the portal invite to ${n} ${n === 1 ? "employee" : "employees"}?`,
            run: (rows) => runBulk("Bulk Resend Invite", bulkResendInviteEmployees, rows),
          },
          {
            id: "export",
            label: "Export selected",
            permission: { key: "hr.employee_export", level: "operate", scope: "team" },
            run: (rows) => handleExportEmployees(rows.map((e) => e.id)),
          },
        ]}
      />
      <DataTable
        columns={list.columns}
        page={employeesQuery.data ? { ...employeesQuery.data, items: list.rows } : undefined}
        layout={list.layout}
        onResize={list.setWidth}
        selection={list.selection}
        selectLabel={(e) => `Select ${e.first_name}${e.last_name ? " " + e.last_name : ""}`}
        isLoading={employeesQuery.isLoading}
        isError={employeesQuery.isError}
        error={employeesQuery.error}
        currentPage={page}
        onPageChange={setPage}
        sort={sort}
        onSortChange={(s) => {
          setSort(s);
          setPage(1);
        }}
        emptyMessage="No employees found matching the current filters."
        rowKey={(e) => e.id}
        onRowClick={(e) => navigate(`/employees/${e.id}`)}
        onRowDoubleClick={(e) => navigate(`/employees/${e.id}`)}
      />

      {/* Security Role Confirmation Modal — owner-only */}
      {roleConfirm && (
        <div
          style={{
            position: "fixed", inset: 0, zIndex: 9999,
            backgroundColor: "rgba(15, 23, 42, 0.7)",
            backdropFilter: "blur(4px)",
            display: "flex", alignItems: "center", justifyContent: "center", padding: "16px",
          }}
          onClick={() => setRoleConfirm(null)}
        >
          <div
            style={{
              background: "#ffffff", borderRadius: "16px", width: "100%", maxWidth: "440px",
              boxShadow: "0 25px 50px -12px rgba(0,0,0,0.35)", border: "1px solid #e2e8f0",
              padding: "32px 28px 24px",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ textAlign: "center", marginBottom: "20px" }}>
              <div style={{ fontSize: "2.5rem", marginBottom: "12px" }}>
                {roleConfirm.action === "promote" ? "👑" : "⬇️"}
              </div>
              <h3 style={{ margin: "0 0 8px", fontSize: "1.05rem", fontWeight: 700, color: "#0f172a" }}>
                {roleConfirm.action === "promote" ? "Grant Administrative Access?" : "Revoke Admin Access?"}
              </h3>
              <p style={{ margin: 0, fontSize: "0.875rem", color: "#64748b", lineHeight: 1.6 }}>
                You are about to{" "}
                {roleConfirm.action === "promote" ? (
                  <>
                    grant{" "}
                    <strong style={{ color: "#0f172a" }}>
                      {roleConfirm.emp.first_name} {roleConfirm.emp.last_name ?? ""}
                    </strong>{" "}
                    full <strong style={{ color: "#6366f1" }}>HR Admin</strong> privileges. They will be able to
                    view employee records, configure leave & attendance, and process payroll.
                  </>
                ) : (
                  <>
                    remove HR Admin privileges from{" "}
                    <strong style={{ color: "#0f172a" }}>
                      {roleConfirm.emp.first_name} {roleConfirm.emp.last_name ?? ""}
                    </strong>.
                    They will revert to a regular employee.
                  </>
                )}
              </p>
            </div>
            <div style={{ display: "flex", gap: "10px", justifyContent: "center" }}>
              <button
                onClick={() => setRoleConfirm(null)}
                style={{
                  padding: "9px 22px", borderRadius: "8px", border: "1px solid #e2e8f0",
                  background: "#fff", color: "#64748b", fontWeight: 600,
                  fontSize: "0.875rem", cursor: "pointer",
                }}
              >
                Cancel
              </button>
              <button
                id="btn-confirm-role-change"
                onClick={handleRoleChange}
                disabled={roleChanging}
                style={{
                  padding: "9px 22px", borderRadius: "8px", border: "none",
                  background: roleConfirm.action === "promote"
                    ? "linear-gradient(135deg, #6366f1, #8b5cf6)"
                    : "linear-gradient(135deg, #dc2626, #b91c1c)",
                  color: "#fff", fontWeight: 600, fontSize: "0.875rem",
                  cursor: roleChanging ? "not-allowed" : "pointer",
                  boxShadow: roleConfirm.action === "promote"
                    ? "0 2px 8px rgba(99,102,241,0.3)"
                    : "0 2px 8px rgba(220,38,38,0.3)",
                }}
              >
                {roleChanging
                  ? roleConfirm.action === "promote" ? "Promoting…" : "Revoking…"
                  : roleConfirm.action === "promote" ? "Confirm Promotion" : "Confirm Revoke"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* F6: Bulk Results Breakdown Modal */}
      {bulkResults && (
        <div
          data-testid="bulk-results-modal"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 9999,
            backgroundColor: "rgba(15, 23, 42, 0.7)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "16px",
          }}
          onClick={() => setBulkResults(null)}
        >
          <div
            style={{
              background: "#ffffff",
              borderRadius: "16px",
              width: "100%",
              maxWidth: "520px",
              boxShadow: "0 25px 50px -12px rgba(0,0,0,0.35)",
              border: "1px solid #e2e8f0",
              padding: "28px",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <h3 style={{ margin: "0 0 16px", fontSize: "1.2rem", fontWeight: 700, color: "#0f172a" }}>
              {bulkResults.actionTitle} Results
            </h3>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "10px", marginBottom: "20px" }}>
              <div style={{ background: "#ecfdf5", border: "1px solid #bbf7d0", padding: "12px", borderRadius: "8px", textAlign: "center" }}>
                <div style={{ fontSize: "1.25rem", fontWeight: 700, color: "#16a34a" }}>
                  {bulkResults.result.succeeded.length}
                </div>
                <div style={{ fontSize: "0.75rem", fontWeight: 600, color: "#15803d", textTransform: "uppercase" }}>
                  Succeeded
                </div>
              </div>
              <div style={{ background: "#fffbeb", border: "1px solid #fde68a", padding: "12px", borderRadius: "8px", textAlign: "center" }}>
                <div style={{ fontSize: "1.25rem", fontWeight: 700, color: "#d97706" }}>
                  {bulkResults.result.skipped.length}
                </div>
                <div style={{ fontSize: "0.75rem", fontWeight: 600, color: "#b45309", textTransform: "uppercase" }}>
                  Skipped
                </div>
              </div>
              <div style={{ background: "#fef2f2", border: "1px solid #fecaca", padding: "12px", borderRadius: "8px", textAlign: "center" }}>
                <div style={{ fontSize: "1.25rem", fontWeight: 700, color: "#dc2626" }}>
                  {bulkResults.result.failed.length}
                </div>
                <div style={{ fontSize: "0.75rem", fontWeight: 600, color: "#b91c1c", textTransform: "uppercase" }}>
                  Failed
                </div>
              </div>
            </div>

            {bulkResults.result.skipped.length > 0 && (
              <div style={{ marginBottom: "16px" }}>
                <h4 style={{ fontSize: "0.85rem", fontWeight: 600, color: "#475569", margin: "0 0 8px" }}>
                  Skipped Details:
                </h4>
                <div style={{ maxHeight: "120px", overflowY: "auto", display: "flex", flexDirection: "column", gap: "6px" }}>
                  {bulkResults.result.skipped.map((s, idx) => (
                    <div
                      key={idx}
                      style={{
                        fontSize: "0.8rem",
                        padding: "6px 10px",
                        background: "#fffbeb",
                        borderRadius: "6px",
                        color: "#92400e",
                        display: "flex",
                        justifyContent: "space-between",
                      }}
                    >
                      <span style={{ fontFamily: "monospace" }}>{s.id.slice(0, 8)}…</span>
                      <span>{s.reason.replace(/_/g, " ")}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {bulkResults.result.failed.length > 0 && (
              <div style={{ marginBottom: "16px" }}>
                <h4 style={{ fontSize: "0.85rem", fontWeight: 600, color: "#dc2626", margin: "0 0 8px" }}>
                  Failures:
                </h4>
                <div style={{ maxHeight: "120px", overflowY: "auto", display: "flex", flexDirection: "column", gap: "6px" }}>
                  {bulkResults.result.failed.map((f, idx) => (
                    <div
                      key={idx}
                      style={{
                        fontSize: "0.8rem",
                        padding: "6px 10px",
                        background: "#fef2f2",
                        borderRadius: "6px",
                        color: "#b91c1c",
                        display: "flex",
                        justifyContent: "space-between",
                      }}
                    >
                      <span style={{ fontFamily: "monospace" }}>{f.id.slice(0, 8)}…</span>
                      <span>{f.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div style={{ textAlign: "right", marginTop: "20px" }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setBulkResults(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Export Polling Status Modal */}
      {exportState.loading && (
        <div
          data-testid="export-progress-modal"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 9999,
            backgroundColor: "rgba(15, 23, 42, 0.7)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "16px",
          }}
        >
          <div
            style={{
              background: "#ffffff",
              borderRadius: "16px",
              width: "100%",
              maxWidth: "400px",
              boxShadow: "0 25px 50px -12px rgba(0,0,0,0.35)",
              border: "1px solid #e2e8f0",
              padding: "28px",
              textAlign: "center",
            }}
          >
            <div className="spinner" style={{ margin: "0 auto 16px" }} />
            <h3 style={{ margin: "0 0 8px", fontSize: "1.1rem", fontWeight: 700, color: "#0f172a" }}>
              Generating CSV Export…
            </h3>
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#64748b" }}>
              Status: <strong>{exportState.status}</strong>. Your download will start automatically once ready.
            </p>
            {exportSlow && (
              <p role="alert" style={{ margin: "12px 0 0", fontSize: "0.85rem", color: "#b45309" }}>
                This is taking longer than expected. The background worker may be offline. You can cancel and try
                again later.
              </p>
            )}
            <button
              type="button"
              className="btn btn-outline"
              style={{ marginTop: "16px" }}
              onClick={handleCancelExport}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
