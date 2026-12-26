import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../../../shared/components/PageHeader";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { usePagination } from "../../../shared/hooks/usePagination";
import { parseApiError } from "../../../shared/api/errors";
import {
  fetchPlatformOverviewStats,
  listPlatformCompanyStats,
  type CompanyStatsItem,
} from "../../platform/api";
import {
  approveCompany,
  listPendingCompanies,
  listCompanies,
  rejectCompany,
  type CompanyApproveResult,
  type CompanyResponse,
} from "../api";
import { CompanyDetailDialog } from "../components/CompanyDetailDialog";
import { formatDate } from "../../../shared/utils/date";

export function AdminDashboardPage() {
  const [activeTab, setActiveTab] = useState<"all" | "pending">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  const { page, limit, setPage } = usePagination();
  const queryClient = useQueryClient();

  const overviewStatsQuery = useQuery({ queryKey: ["platform", "stats", "overview"], queryFn: fetchPlatformOverviewStats, retry: false });
  const companyStatsQuery = useQuery({
    queryKey: ["platform", "stats", "companies", { page, limit, status: statusFilter, search: searchQuery }],
    queryFn: () => listPlatformCompanyStats({ page, limit, status: statusFilter, search: searchQuery }),
    enabled: activeTab === "all",
    placeholderData: (prev) => prev,
  });

  // Pending companies query
  const pendingQuery = useQuery({
    queryKey: ["companies", "pending", { page, limit }],
    queryFn: () => listPendingCompanies(page, limit),
    enabled: activeTab === "pending",
    placeholderData: (prev) => prev,
  });

  // All companies query
  const allCompaniesQuery = useQuery({
    queryKey: ["companies", "all", { page, limit, status: statusFilter, q: searchQuery }],
    queryFn: () => listCompanies({ page, limit, status: statusFilter, q: searchQuery }),
    enabled: activeTab === "all",
    placeholderData: (prev) => prev,
  });

  const [approveTarget, setApproveTarget] = useState<CompanyResponse | null>(null);
  const [rejectTarget, setRejectTarget] = useState<CompanyResponse | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [approved, setApproved] = useState<CompanyApproveResult | null>(null);

  // The company dialog (shared with the platform dashboard, package 25 phase 3).
  const [openCompanyId, setOpenCompanyId] = useState<string | null>(null);

  async function refreshCompanies() {
    await queryClient.invalidateQueries({ queryKey: ["companies"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    await queryClient.invalidateQueries({ queryKey: ["platform", "stats"] });
  }

  function openEditModal(company: CompanyResponse) {
    setOpenCompanyId(company.id);
  }

  async function handleApprove() {
    if (!approveTarget) return;
    setBusy(true);
    setActionError(null);
    try {
      const result = await approveCompany(approveTarget.id);
      setApproved(result);
      setApproveTarget(null);
      await refreshCompanies();
    } catch (err) {
      setActionError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleReject() {
    if (!rejectTarget) return;
    if (!rejectReason.trim()) {
      setActionError("A reason is required.");
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      await rejectCompany(rejectTarget.id, rejectReason.trim());
      setRejectTarget(null);
      setRejectReason("");
      await refreshCompanies();
    } catch (err) {
      setActionError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const allColumns: DataTableColumn<CompanyResponse>[] = [
    {
      key: "name",
      label: "Company Name",
      render: (c) => (
        <span
          style={{ cursor: "pointer", color: "var(--color-primary, #2563eb)", fontWeight: 700 }}
          onClick={(e) => {
            e.stopPropagation();
            openEditModal(c);
          }}
          title="Click to view company details"
        >
          {c.name}
        </span>
      ),
    },
    {
      key: "code",
      label: "Code",
      render: (c) => <code style={{ fontSize: "11px", padding: "2px 6px" }}>{c.code}</code>,
    },
    { key: "email", label: "Email", render: (c) => c.email },
    { key: "industry", label: "Industry", render: (c) => c.industry ?? "—" },
    {
      key: "headcount",
      label: "Active Workforce",
      render: (c) => {
        const statsRow = companyStatsQuery.data?.items?.find((s: CompanyStatsItem) => s.company_id === c.id);
        const count = statsRow ? statsRow.headcount : "—";
        return (
          <span style={{ fontWeight: 600, color: "#334155" }} title="Total active employees in company">
            👥 {count}
          </span>
        );
      },
    },
    {
      key: "status",
      label: "Status",
      render: (c) => {
        let badgeClass = "badge badge-muted";
        if (c.status === "active") badgeClass = "badge badge-success";
        else if (c.status === "pending") badgeClass = "badge badge-warning";
        else if (c.status === "rejected") badgeClass = "badge badge-danger";
        else if (c.status === "suspended") badgeClass = "badge badge-danger";
        return <span className={badgeClass}>{c.status.toUpperCase()}</span>;
      },
    },
    { key: "created_at", label: "Registered", render: (c) => formatDate(c.created_at) },
    {
      key: "actions",
      label: "Actions",
      render: (c) => (
        <div className="row" style={{ gap: "var(--space-2)" }}>
          <button
            className="btn btn-sm btn-outline"
            onClick={(e) => {
              e.stopPropagation();
              openEditModal(c);
            }}
            title="View company details and totals"
          >
            📋 Details
          </button>
          {c.status === "pending" && (
            <>
              <button
                className="btn btn-sm btn-primary"
                onClick={(e) => {
                  e.stopPropagation();
                  setApproveTarget(c);
                }}
              >
                Approve
              </button>
              <button
                className="btn btn-sm btn-danger"
                onClick={(e) => {
                  e.stopPropagation();
                  setRejectTarget(c);
                }}
              >
                Reject
              </button>
            </>
          )}
        </div>
      ),
    },
  ];

  const pendingColumns: DataTableColumn<CompanyResponse>[] = [
    { key: "name", label: "Name", render: (c) => c.name },
    { key: "code", label: "Code", render: (c) => c.code },
    { key: "subdomain", label: "Workspace URL", render: (c) => c.subdomain ? `${c.subdomain}.ems-pro.com` : "—" },
    { key: "company_size", label: "Size", render: (c) => c.company_size ?? "—" },
    { key: "email", label: "Email", render: (c) => c.email },
    { key: "industry", label: "Industry", render: (c) => c.industry ?? "—" },
    { key: "created_at", label: "Registered", render: (c) => formatDate(c.created_at) },
    {
      key: "actions",
      label: "Actions",
      render: (c) => (
        <div className="row" style={{ gap: "var(--space-2)" }}>
          <button className="btn btn-sm btn-primary" onClick={() => setApproveTarget(c)}>
            Approve
          </button>
          <button className="btn btn-sm btn-danger" onClick={() => setRejectTarget(c)}>
            Reject
          </button>
        </div>
      ),
    },
  ];

  const overview = overviewStatsQuery.data;
  const totalEmployeesCount = overview?.total_employees ?? 0;
  const pendingApprovalsCount = overview?.companies_by_status?.pending ?? 0;

  return (
    <div>

      {overview && (
        <div className="stat-grid mb-6">
          <div
            className="card"
            style={{ cursor: "pointer", border: activeTab === "pending" ? "2px solid var(--color-primary)" : undefined }}
            onClick={() => setActiveTab("pending")}
          >
            <div className="stat-label">Pending approvals</div>
            <div className="stat-value">{pendingApprovalsCount}</div>
            <div className="text-xs text-muted mt-1">Click to view pending requests</div>
          </div>
          <div
            className="card"
            title="Total active workforce across all companies"
          >
            <div className="stat-label">Total Active Workforce</div>
            <div className="stat-value">{totalEmployeesCount}</div>
            <div className="text-xs text-muted mt-1">Total active employees across platform</div>
          </div>
          {overview?.total_users != null && (
            <div className="card" title="Total registered user logins across platform">
              <div className="stat-label">Platform user accounts</div>
              <div className="stat-value">{overview.total_users}</div>
              <div className="text-xs text-muted mt-1">Total user credentials created</div>
            </div>
          )}
          {Object.entries(overview?.companies_by_status || {}).map(([status, count]) => (
            <div
              className="card"
              key={status}
              style={{
                cursor: "pointer",
                border: activeTab === "all" && statusFilter === status ? "2px solid var(--color-primary)" : undefined,
              }}
              onClick={() => {
                setActiveTab("all");
                setStatusFilter(status);
              }}
            >
              <div className="stat-label">Companies — {status}</div>
              <div className="stat-value">{count}</div>
              <div className="text-xs text-muted mt-1">Click to filter by {status}</div>
            </div>
          ))}
        </div>
      )}

      {approved && (
        <div className="alert alert-success stack mb-4">
          <div>
            Approved <strong>{approved.company.name}</strong>. Login credentials for{" "}
            <code>{approved.hr_admin_email}</code> have been sent (and copied to your inbox).
          </div>
          <button
            className="btn btn-sm btn-ghost"
            style={{ width: "fit-content" }}
            onClick={() => setApproved(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="row mb-4" style={{ gap: "var(--space-2)", borderBottom: "1px solid var(--color-border)", paddingBottom: "var(--space-2)" }}>
        <button
          className={`btn btn-sm ${activeTab === "all" ? "btn-primary" : "btn-ghost"}`}
          onClick={() => {
            setActiveTab("all");
            setPage(1);
          }}
        >
          🏢 All Registered Companies
        </button>
        <button
          className={`btn btn-sm ${activeTab === "pending" ? "btn-primary" : "btn-ghost"}`}
          onClick={() => {
            setActiveTab("pending");
            setPage(1);
          }}
        >
          ⏳ Pending Approvals {pendingApprovalsCount > 0 ? `(${pendingApprovalsCount})` : ""}
        </button>
      </div>

      {activeTab === "all" && (
        <>
          <div className="card mb-4" style={{ padding: "var(--space-3)" }}>
            <div className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap", alignItems: "center" }}>
              <div style={{ flex: 1, minWidth: "220px" }}>
                <input
                  type="text"
                  placeholder="🔍 Search by company name or code..."
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    setPage(1);
                  }}
                  className="input"
                  style={{ width: "100%" }}
                />
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                <span className="text-sm font-semibold">Status:</span>
                <select
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value);
                    setPage(1);
                  }}
                  className="input"
                  style={{ width: "auto" }}
                >
                  <option value="all">All Statuses</option>
                  <option value="active">Active</option>
                  <option value="pending">Pending</option>
                  <option value="rejected">Rejected</option>
                  <option value="suspended">Suspended</option>
                </select>
              </div>
              {(searchQuery || statusFilter !== "all") && (
                <button
                  className="btn btn-sm btn-ghost"
                  onClick={() => {
                    setSearchQuery("");
                    setStatusFilter("all");
                    setPage(1);
                  }}
                >
                  Clear Filters
                </button>
              )}
            </div>
          </div>

          <DataTable
            columns={allColumns}
            page={allCompaniesQuery.data}
            isLoading={allCompaniesQuery.isLoading}
            isError={allCompaniesQuery.isError}
            error={allCompaniesQuery.error}
            currentPage={page}
            onPageChange={setPage}
            sort={null}
            onSortChange={() => {}}
            emptyMessage="No companies found matching the criteria."
            rowKey={(c) => c.id}
            onRowClick={(c) => openEditModal(c)}
          />
        </>
      )}

      {activeTab === "pending" && (
        <>
          <PageHeader title="Pending Company Approvals" />
          <DataTable
            columns={pendingColumns}
            page={pendingQuery.data}
            isLoading={pendingQuery.isLoading}
            isError={pendingQuery.isError}
            error={pendingQuery.error}
            currentPage={page}
            onPageChange={setPage}
            sort={null}
            onSortChange={() => {}}
            emptyMessage="No companies awaiting approval."
            rowKey={(c) => c.id}
          />
        </>
      )}

      {openCompanyId && (
        <CompanyDetailDialog
          companyId={openCompanyId}
          onClose={() => setOpenCompanyId(null)}
          onChanged={refreshCompanies}
        />
      )}

      {/* Confirm Approve Dialog */}
      <ConfirmDialog
        open={Boolean(approveTarget)}
        title="Approve company?"
        message={
          actionError ??
          `Approving ${approveTarget?.name ?? ""} seeds its departments, leave types, and company settings, creates the Owner account for the company email, and sends the sign-in details by email.`
        }
        confirmLabel="Approve"
        busy={busy}
        onConfirm={handleApprove}
        onCancel={() => {
          setApproveTarget(null);
          setActionError(null);
        }}
      />

      {/* Reject Dialog */}
      {rejectTarget && (
        <div className="modal-backdrop" onClick={() => setRejectTarget(null)}>
          <div className="modal stack" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header" style={{ marginBottom: "var(--space-2)" }}>
              <h3>Reject {rejectTarget.name}?</h3>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => {
                  setRejectTarget(null);
                  setActionError(null);
                }}
                disabled={busy}
                title="Close"
              >
                ✕
              </button>
            </div>
            {actionError && <div className="alert alert-error">{actionError}</div>}
            <div className="field">
              <label htmlFor="reject_reason">Reason</label>
              <textarea
                id="reject_reason"
                rows={3}
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                autoFocus
              />
            </div>
            <div className="row-end">
              <button
                className="btn"
                onClick={() => {
                  setRejectTarget(null);
                  setActionError(null);
                }}
                disabled={busy}
              >
                Cancel
              </button>
              <button className="btn btn-danger" onClick={handleReject} disabled={busy}>
                {busy ? "Working…" : "Reject"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

