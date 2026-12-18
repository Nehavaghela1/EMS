import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { usePagination } from "../../../shared/hooks/usePagination";
import { parseApiError } from "../../../shared/api/errors";
import { CalendarView } from "../components/CalendarView";
import { MySpaceOverview } from "../components/MySpaceOverview";
import { EmployeeDashboard } from "../dashboards/EmployeeDashboard";
import { TeamDashboard } from "../dashboards/TeamDashboard";
import { HrDashboard } from "../dashboards/HrDashboard";
import { OwnerDashboard } from "../dashboards/OwnerDashboard";
import { fetchDashboard, fetchAnnouncements } from "../api";
import {
  listCompanies,
  getCompanyDetail,
  updateCompanyByAdmin,
  type CompanyResponse,
  type CompanyDetailResponse,
  type AdminCompanyUpdateInput,
} from "../../identity/api";
import { getActivePIP } from "../../performance/api";
import { useAuth } from "../../../app/auth-context";
import { formatDate } from "../../../shared/utils/date";

function Stat({ label, value, to, subtitle }: { label: string; value: React.ReactNode; to?: string; subtitle?: string }) {
  const content = (
    <div className="card" style={to ? { cursor: "pointer" } : undefined}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {subtitle && <div className="text-xs text-muted mt-1">{subtitle}</div>}
    </div>
  );

  if (to) {
    return <Link to={to} style={{ textDecoration: "none", color: "inherit" }}>{content}</Link>;
  }
  return content;
}

/**
 * Page 6 (Spec 14.3): one page against GET /dashboard, rendering whichever
 * of Spec 11.10's four role shapes comes back — not four separate pages.
 * super_admin also has its own page (5, `/admin`) with the platform-stats
 * subset of this same payload plus pending-company approve/reject actions
 * this endpoint doesn't provide; this page still renders the super_admin
 * shape too so the route works for any authenticated role, per Spec
 * 14.3's "Auth" access column.
 */

type Space = "my" | "team" | "org";
type Tab = "overview" | "dashboard" | "calendar";

const COVERS = [
  { label: "Forest Green", bg: "linear-gradient(135deg, #064e3b 0%, #0f766e 50%, #1e3a8a 100%)" },
  { label: "Ocean Blue", bg: "linear-gradient(135deg, #1e3a8a 0%, #2563eb 50%, #0284c7 100%)" },
  { label: "Sunset", bg: "linear-gradient(135deg, #7c2d12 0%, #c2410c 50%, #db2777 100%)" },
  { label: "Slate", bg: "linear-gradient(135deg, #0f172a 0%, #334155 100%)" },
];

/**
 * Home (package UI-03). Which part of Home is on screen is the address:
 * `?space=my|team|org&tab=overview|dashboard|calendar`, chosen from the scope tabs and
 * sub-navbar ScopeNav draws from moduleNav.ts. This page draws no tab bar of its own.
 *
 *  - My Space: Overview, the employee Dashboard (customizable, saved on the server),
 *    Calendar.
 *  - Team: the manager's team dashboard; the team calendar.
 *  - Organization: the HR or the owner dashboard, chosen from the role the /dashboard
 *    response itself returns (cards inside are still drawn by grant); the org calendar.
 *    No greeting here.
 *
 * Super admin keeps the platform overview, whatever the address.
 */
export function DashboardPage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const space: Space = params.get("space") === "team" ? "team" : params.get("space") === "org" ? "org" : "my";
  const tabParam = params.get("tab");
  const tab: Tab = tabParam === "dashboard" || tabParam === "calendar" ? tabParam : "overview";

  const { data, isLoading, isError, error } = useQuery({ queryKey: ["dashboard"], queryFn: fetchDashboard });
  const announcementsQuery = useQuery({ queryKey: ["announcements"], queryFn: fetchAnnouncements });
  const activePipQuery = useQuery({
    queryKey: ["active_pip", user?.employee?.id],
    queryFn: () => getActivePIP(user!.employee!.id),
    enabled: Boolean(user?.employee?.id) && space === "my",
  });

  if (isLoading) {
    return (
      <div className="row" style={{ padding: "2rem 0" }}>
        <div className="spinner" />
        <span className="text-muted">Loading dashboard...</span>
      </div>
    );
  }
  if (isError) return <div className="alert alert-error">{parseApiError(error).message}</div>;

  if (data?.role === "super_admin") return <SuperAdminOverview data={data.data} />;

  const activePip = activePipQuery.data;
  return (
    <div className="stack" style={{ gap: "1rem" }}>
      {space === "my" && activePip && (
        <div
          className="card"
          style={{ backgroundColor: "#fffbeb", borderColor: "#f59e0b", borderLeft: "5px solid #d97706", padding: "1rem 1.25rem" }}
        >
          <div className="flex justify-between items-center" style={{ flexWrap: "wrap", gap: "10px" }}>
            <strong style={{ color: "#92400e", fontSize: "0.95rem" }}>
              You are on a performance improvement plan until {formatDate(activePip.end_date)}.
            </strong>
            <Link to="/performance/goals" className="btn btn-sm" style={{ backgroundColor: "#d97706", color: "#ffffff" }}>
              Review your targets
            </Link>
          </div>
        </div>
      )}

      {tab === "calendar" ? (
        <CalendarView scope={space} />
      ) : space === "my" && tab === "dashboard" ? (
        <EmployeeDashboard />
      ) : space === "my" ? (
        <>
          <CoverBanner />
          <MySpaceOverview announcements={announcementsQuery.data ?? []} />
        </>
      ) : space === "team" ? (
        <TeamDashboard data={data?.role === "manager" ? data.data : null} />
      ) : data?.role === "owner" ? (
        <OwnerDashboard data={data.data} />
      ) : (
        <HrDashboard data={data?.role === "hr_admin" ? data.data : null} />
      )}
    </div>
  );
}

function CoverBanner() {
  // The cover is a look-and-feel choice for this browser only; it carries no data.
  const [cover, setCover] = useState<string>(() => {
    try {
      return localStorage.getItem("ems_home_cover_v1") || COVERS[0].bg;
    } catch {
      return COVERS[0].bg;
    }
  });
  const [open, setOpen] = useState(false);
  function choose(bg: string) {
    setCover(bg);
    setOpen(false);
    try {
      localStorage.setItem("ems_home_cover_v1", bg);
    } catch {
      // storage unavailable
    }
  }
  return (
    <div
      style={{
        position: "relative",
        height: "110px",
        borderRadius: "10px",
        background: cover,
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "flex-end",
        padding: "0.75rem",
      }}
    >
      <button type="button" className="btn btn-sm" onClick={() => setOpen((v) => !v)} title="Cover theme">
        •••
      </button>
      {open && (
        <div
          style={{
            position: "absolute",
            top: "44px",
            right: "12px",
            width: "210px",
            background: "#ffffff",
            border: "1px solid #e2e8f0",
            borderRadius: "8px",
            zIndex: 50,
            padding: "0.5rem",
            display: "grid",
            gap: "4px",
          }}
        >
          {COVERS.map((c) => (
            <button key={c.label} type="button" className="btn btn-sm btn-ghost" onClick={() => choose(c.bg)}>
              {c.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function SuperAdminOverview({
  data,
}: {
  data: { pending_approvals: number; platform_user_count: number; company_counts_by_status: Record<string, number> };
}) {
  return (
    <div className="stack">
      <div className="row-between mb-2">
        <h3 className="mb-0">Platform Overview</h3>
        <Link to="/admin" className="btn btn-sm btn-ghost">
          Go to Approvals & Pending Queue →
        </Link>
      </div>
      <div className="stat-grid mb-4">
        <Stat label="Pending approvals" value={data.pending_approvals} to="/admin" subtitle="Click to view & approve" />
        <Stat label="Platform users" value={data.platform_user_count} subtitle="Across all companies" />
        {Object.entries(data.company_counts_by_status).map(([status, count]) => (
          <Stat key={status} label={`Companies — ${status}`} value={count} subtitle={`Total ${status} tenants`} />
        ))}
      </div>
      <SuperAdminCompaniesSection />
    </div>
  );
}

function SuperAdminCompaniesSection() {
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const { page, limit, setPage } = usePagination(10);
  const queryClient = useQueryClient();

  const companiesQuery = useQuery({
    queryKey: ["companies", "dashboard", { page, limit, status: statusFilter, q: searchQuery }],
    queryFn: () => listCompanies({ page, limit, status: statusFilter, q: searchQuery }),
    placeholderData: (prev) => prev,
  });

  // Modal edit state
  const [editTargetId, setEditTargetId] = useState<string | null>(null);
  const [editFormData, setEditFormData] = useState<AdminCompanyUpdateInput>({});
  const [editLoading, setEditLoading] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [editSuccess, setEditSuccess] = useState<string | null>(null);
  const [companyDetail, setCompanyDetail] = useState<CompanyDetailResponse | null>(null);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["companies"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  }

  async function openEdit(company: CompanyResponse) {
    setEditTargetId(company.id);
    setEditLoading(true);
    setEditError(null);
    setEditSuccess(null);
    try {
      const detail = await getCompanyDetail(company.id);
      setCompanyDetail(detail);
      setEditFormData({
        name: detail.name || "",
        phone: detail.phone || "",
        industry: detail.industry || "",
        status: detail.status || "active",
        address: (detail as any).address || "",
        city: (detail as any).city || "",
        state: (detail as any).state || "",
        pincode: (detail as any).pincode || "",
        website: (detail as any).website || "",
      });
    } catch (err) {
      setEditError(parseApiError(err).message);
    } finally {
      setEditLoading(false);
    }
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!editTargetId) return;
    setBusy(true);
    setEditError(null);
    setEditSuccess(null);
    try {
      await updateCompanyByAdmin(editTargetId, editFormData);
      setEditSuccess("Company updated successfully!");
      await refresh();
      setTimeout(() => {
        setEditTargetId(null);
        setEditSuccess(null);
      }, 900);
    } catch (err) {
      setEditError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const columns: DataTableColumn<CompanyResponse>[] = [
    { key: "name", label: "Company Name", render: (c) => <strong>{c.name}</strong> },
    {
      key: "code",
      label: "Code",
      render: (c) => <code style={{ fontSize: "11px", padding: "2px 6px" }}>{c.code}</code>,
    },
    { key: "email", label: "Company Email", render: (c) => c.email },
    { key: "industry", label: "Industry", render: (c) => c.industry ?? "—" },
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
      label: "Action",
      render: (c) => (
        <button
          className="btn btn-sm btn-ghost"
          onClick={() => openEdit(c)}
          title="View metrics or edit company profile"
        >
          View / Edit
        </button>
      ),
    },
  ];

  return (
    <div className="card mt-4" style={{ padding: "var(--space-4)" }}>
      <div className="row-between mb-4">
        <div>
          <h3 className="mb-0">🏢 Registered Companies Directory</h3>
          <span className="text-xs text-muted">
            All onboarded client companies across the EMS platform
          </span>
        </div>
        <Link to="/admin" className="btn btn-sm btn-primary">
          Open Full Management Portal →
        </Link>
      </div>

      <div className="row mb-4" style={{ gap: "var(--space-3)", flexWrap: "wrap", alignItems: "center" }}>
        <div style={{ flex: 1, minWidth: "220px" }}>
          <input
            type="text"
            placeholder="🔍 Search company by name or code..."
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
          <span className="text-sm font-semibold">Filter:</span>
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
            Reset
          </button>
        )}
      </div>

      <DataTable
        columns={columns}
        page={companiesQuery.data}
        isLoading={companiesQuery.isLoading}
        isError={companiesQuery.isError}
        error={companiesQuery.error}
        currentPage={page}
        onPageChange={setPage}
        sort={null}
        onSortChange={() => {}}
        emptyMessage="No companies found."
        rowKey={(c) => c.id}
      />

      {/* Edit Modal */}
      {editTargetId && (
        <div className="modal-backdrop" onClick={() => setEditTargetId(null)}>
          <div
            className="modal stack"
            style={{ maxWidth: "600px", width: "95%" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header" style={{ marginBottom: "var(--space-2)" }}>
              <h3>🏢 Company Details & Edit Profile</h3>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => setEditTargetId(null)}
                disabled={busy}
                title="Close"
              >
                ✕
              </button>
            </div>

            {editLoading ? (
              <div className="row justify-center py-6">
                <div className="spinner" />
                <span className="ml-2 text-muted">Loading profile...</span>
              </div>
            ) : (
              <form onSubmit={handleSave} className="stack">
                {editError && <div className="alert alert-error">{editError}</div>}
                {editSuccess && <div className="alert alert-success">{editSuccess}</div>}

                {companyDetail && (
                  <div className="card mb-3" style={{ background: "var(--color-bg-subtle)", padding: "var(--space-3)" }}>
                    <div className="stat-grid" style={{ gridTemplateColumns: "repeat(3, 1fr)", gap: "var(--space-2)" }}>
                      <div>
                        <span className="text-xs text-muted block">Company Code</span>
                        <code>{companyDetail.code}</code>
                      </div>
                      <div>
                        <span className="text-xs text-muted block">Total Users</span>
                        <strong>{companyDetail.counts?.users ?? 0}</strong>
                      </div>
                      <div>
                        <span className="text-xs text-muted block">Departments</span>
                        <strong>{companyDetail.counts?.departments ?? 0}</strong>
                      </div>
                      <div>
                        <span className="text-xs text-muted block">Registered</span>
                        <span>{formatDate(companyDetail.created_at)}</span>
                      </div>
                      <div>
                        <span className="text-xs text-muted block">Approved Date</span>
                        <span>{companyDetail.approved_at ? formatDate(companyDetail.approved_at) : "—"}</span>
                      </div>
                      <div>
                        <span className="text-xs text-muted block">Registered Email</span>
                        <span style={{ fontSize: "12px", wordBreak: "break-all" }}>{companyDetail.email}</span>
                      </div>
                    </div>
                  </div>
                )}

                <div className="row" style={{ gap: "var(--space-3)" }}>
                  <div className="field" style={{ flex: 2 }}>
                    <label>Company Name *</label>
                    <input
                      type="text"
                      required
                      value={editFormData.name ?? ""}
                      onChange={(e) => setEditFormData({ ...editFormData, name: e.target.value })}
                    />
                  </div>
                  <div className="field" style={{ flex: 1 }}>
                    <label>Status</label>
                    <select
                      value={editFormData.status ?? "active"}
                      onChange={(e) => setEditFormData({ ...editFormData, status: e.target.value })}
                    >
                      <option value="active">Active</option>
                      <option value="pending">Pending</option>
                      <option value="suspended">Suspended</option>
                      <option value="rejected">Rejected</option>
                    </select>
                  </div>
                </div>

                <div className="row" style={{ gap: "var(--space-3)" }}>
                  <div className="field" style={{ flex: 1 }}>
                    <label>Industry</label>
                    <input
                      type="text"
                      value={editFormData.industry ?? ""}
                      onChange={(e) => setEditFormData({ ...editFormData, industry: e.target.value })}
                    />
                  </div>
                  <div className="field" style={{ flex: 1 }}>
                    <label>Phone</label>
                    <input
                      type="text"
                      value={editFormData.phone ?? ""}
                      onChange={(e) => setEditFormData({ ...editFormData, phone: e.target.value })}
                    />
                  </div>
                </div>

                <div className="field">
                  <label>Website</label>
                  <input
                    type="text"
                    placeholder="https://..."
                    value={editFormData.website ?? ""}
                    onChange={(e) => setEditFormData({ ...editFormData, website: e.target.value })}
                  />
                </div>

                <div className="field">
                  <label>Address</label>
                  <input
                    type="text"
                    value={editFormData.address ?? ""}
                    onChange={(e) => setEditFormData({ ...editFormData, address: e.target.value })}
                  />
                </div>

                <div className="row" style={{ gap: "var(--space-3)" }}>
                  <div className="field" style={{ flex: 1 }}>
                    <label>City</label>
                    <input
                      type="text"
                      value={editFormData.city ?? ""}
                      onChange={(e) => setEditFormData({ ...editFormData, city: e.target.value })}
                    />
                  </div>
                  <div className="field" style={{ flex: 1 }}>
                    <label>State</label>
                    <input
                      type="text"
                      value={editFormData.state ?? ""}
                      onChange={(e) => setEditFormData({ ...editFormData, state: e.target.value })}
                    />
                  </div>
                  <div className="field" style={{ flex: 1 }}>
                    <label>Pincode</label>
                    <input
                      type="text"
                      value={editFormData.pincode ?? ""}
                      onChange={(e) => setEditFormData({ ...editFormData, pincode: e.target.value })}
                    />
                  </div>
                </div>

                <div className="row-end" style={{ gap: "var(--space-2)", marginTop: "var(--space-3)" }}>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => setEditTargetId(null)}
                    disabled={busy}
                  >
                    Cancel
                  </button>
                  <button type="submit" className="btn btn-primary" disabled={busy}>
                    {busy ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
