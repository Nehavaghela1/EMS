import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { LoginPage } from "../modules/identity/pages/LoginPage";
import { RegisterCompanyPage } from "../modules/identity/pages/RegisterCompanyPage";
import { ActivatePage } from "../modules/identity/pages/ActivatePage";
import { ForgotPasswordPage } from "../modules/identity/pages/ForgotPasswordPage";
import { AdminDashboardPage } from "../modules/identity/pages/AdminDashboardPage";
import { SettingsPage } from "../modules/identity/pages/SettingsPage";
import { CreateWorkspacePage } from "../modules/identity/pages/CreateWorkspacePage";
import { DashboardPage } from "../modules/platform/pages/DashboardPage";
import { EmployeeListPage } from "../modules/hr/pages/EmployeeListPage";
import { EmployeeProfilePage } from "../modules/hr/pages/EmployeeProfilePage";
import { EmployeeFormPage } from "../modules/hr/pages/EmployeeFormPage";
import { DepartmentListPage } from "../modules/hr/pages/DepartmentListPage";
import { PlatformActivityPage } from "../modules/platform/pages/PlatformActivityPage";
import { PlatformHealthPage } from "../modules/platform/pages/PlatformHealthPage";
import { PlatformPayrollPage } from "../modules/platform/pages/PlatformPayrollPage";
import { PlatformStatutoryPage } from "../modules/platform/pages/PlatformStatutoryPage";
import { AttendancePage } from "../modules/time_leave/pages/AttendancePage";
import { LeavePage } from "../modules/time_leave/pages/LeavePage";
import { ShiftsPage } from "../modules/time_leave/pages/ShiftsPage";
import { HolidaysPage } from "../modules/time_leave/pages/HolidaysPage";
import { PayrollSetupPage } from "../modules/payroll/pages/PayrollSetupPage";
import { PayrollRunPage } from "../modules/payroll/pages/PayrollRunPage";
import { MyPayslipPage } from "../modules/payroll/pages/MyPayslipPage";

import { PayrollDocumentsPage } from "../modules/payroll/pages/PayrollDocumentsPage";
import { ReimbursementsPage } from "../modules/payroll/pages/ReimbursementsPage";
import { PerformanceCyclesPage } from "../modules/performance/pages/PerformanceCyclesPage";
import { MyGoalsPage } from "../modules/performance/pages/MyGoalsPage";
import { TeamGoalsPage } from "../modules/performance/pages/TeamGoalsPage";
import { PerformanceReviewPage } from "../modules/performance/pages/PerformanceReviewPage";
import { PerformanceSummariesPage } from "../modules/performance/pages/PerformanceSummariesPage";
import { ProjectsListPage } from "../modules/projects/pages/ProjectsListPage";
import { ProjectDetailPage } from "../modules/projects/pages/ProjectDetailPage";
import { TimesheetsPage } from "../modules/projects/pages/TimesheetsPage";
import { LocationListPage } from "../modules/settings/pages/LocationListPage";
import { LocationFormPage } from "../modules/settings/pages/LocationFormPage";
import { RolesPermissionsPage } from "../modules/settings/pages/RolesPermissionsPage";
import { GroupsPage } from "../modules/settings/pages/GroupsPage";
import { ApprovalsPage } from "../modules/settings/pages/ApprovalsPage";
import { NotificationsPage } from "../modules/settings/pages/NotificationsPage";
import { TemplatesPage } from "../modules/settings/pages/TemplatesPage";
import { ImportExportPage } from "../modules/settings/pages/ImportExportPage";
import { PoliciesPage } from "../modules/settings/pages/PoliciesPage";
import { PayrollInputsPage } from "../modules/payroll/pages/PayrollInputsPage";
import { OvertimePage } from "../modules/settings/pages/OvertimePage";
import { SecurityPage } from "../modules/identity/pages/SecurityPage";
import { SettingsLayout } from "../modules/settings/layout/SettingsLayout";
import {
  AttendanceSettings,
  CompanyProfileSettings,
  EmployeeCodeSettings,
  ExitReasonSettings,
  LeaveSettings,
  NoticePeriodSettings,
  PayrollCheckSettings,
  PayrollSettings,
  ProfileChangeSettings,
  SignInPolicySettings,
} from "../modules/settings/pages/ModuleSettingsPages";
import { RaisesPage } from "../modules/payroll/pages/RaisesPage";
import { AuditLogPage } from "../modules/platform/pages/AuditLogPage";
import { AnnouncementsPage } from "../modules/platform/pages/AnnouncementsPage";
import { OrgChartPage } from "../modules/hr/pages/OrgChartPage";
import { ClearanceQueuePage } from "../modules/hr/pages/ClearanceQueuePage";
import { ClearanceChecklistPage } from "../modules/settings/pages/ClearanceChecklistPage";
import { ApprovalInboxPage } from "../modules/platform/pages/ApprovalInboxPage";
import { MyProfileChangesPage } from "../modules/hr/pages/MyProfileChangesPage";
import { MyLettersPage } from "../modules/hr/pages/MyLettersPage";
import { LetterRequestsPage } from "../modules/hr/pages/LetterRequestsPage";
import { PostAnnouncementPage } from "../modules/platform/pages/PostAnnouncementPage";
import { RequireAuth } from "../shared/components/RequireAuth";
import { RoleGuard } from "../shared/components/RoleGuard";
import { PublicOnly } from "../shared/components/PublicOnly";
import { NotFoundPage } from "../shared/components/NotFoundPage";
import type { UserRole } from "./auth-context";
import { AppLayout } from "./AppLayout";

import { useAuth } from "./auth-context";
import { landingPathForRole } from "./role-landing";

/** Composes the three layers every protected page needs, in order:
 * signed-in at all (`RequireAuth`) → permitted for this role (`RoleGuard`,
 * optional) → the shell (`AppLayout`). */
function Protected({ roles, children }: { roles?: UserRole[]; children: ReactNode }) {
  const withLayout = <AppLayout>{children}</AppLayout>;
  return <RequireAuth>{roles ? <RoleGuard roles={roles}>{withLayout}</RoleGuard> : withLayout}</RequireAuth>;
}

/** Every public route (Spec 14.3 pages 1-4) is wrapped the same way: a
 * signed-in user hitting it is sent to their landing page instead of
 * seeing a form for a session they already have. */
function Public({ children }: { children: ReactNode }) {
  return <PublicOnly>{children}</PublicOnly>;
}

function RoleDefaultRedirect() {
  const { user } = useAuth();
  return <Navigate to={user ? landingPathForRole(user.role) : "/login"} replace />;
}

const ALL_COMPANY_ROLES: UserRole[] = ["owner", "employee", "manager", "hr_admin"];

export function AppRouter() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <Public>
            <LoginPage />
          </Public>
        }
      />
      <Route
        path="/register-company"
        element={
          <Public>
            <RegisterCompanyPage />
          </Public>
        }
      />
      <Route
        path="/activate/:token"
        element={<ActivatePage />}
      />
      <Route
        path="/forgot-password"
        element={
          <Public>
            <ForgotPasswordPage />
          </Public>
        }
      />

      <Route
        path="/dashboard"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <DashboardPage />
          </Protected>
        }
      />
      <Route
        path="/admin"
        element={
          <Protected roles={["super_admin"]}>
            <AdminDashboardPage />
          </Protected>
        }
      />
      {/* Platform statistics the console never surfaced. Super admin only:
          these are aggregates across companies, never a company's own data. */}
      <Route
        path="/admin/statutory"
        element={
          <Protected roles={["super_admin"]}>
            <PlatformStatutoryPage />
          </Protected>
        }
      />
      <Route
        path="/admin/payroll"
        element={
          <Protected roles={["super_admin"]}>
            <PlatformPayrollPage />
          </Protected>
        }
      />
      <Route
        path="/admin/activity"
        element={
          <Protected roles={["super_admin"]}>
            <PlatformActivityPage />
          </Protected>
        }
      />
      <Route
        path="/admin/health"
        element={
          <Protected roles={["super_admin"]}>
            <PlatformHealthPage />
          </Protected>
        }
      />

      <Route
        path="/attendance"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <AttendancePage />
          </Protected>
        }
      />
      <Route
        path="/leaves"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <LeavePage />
          </Protected>
        }
      />
      <Route
        path="/shifts"
        element={
          <Protected roles={["employee", "manager", "hr_admin", "owner"]}>
            <ShiftsPage />
          </Protected>
        }
      />
      <Route
        path="/holidays"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <HolidaysPage />
          </Protected>
        }
      />

      <Route
        path="/employees"
        element={
          <Protected roles={["hr_admin", "manager", "owner"]}>
            <EmployeeListPage />
          </Protected>
        }
      />
      <Route
        path="/employees/new"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <EmployeeFormPage />
          </Protected>
        }
      />
      <Route
        path="/employees/:id/edit"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <EmployeeFormPage />
          </Protected>
        }
      />
      <Route
        path="/employees/:id"
        element={
          <Protected roles={["hr_admin", "manager", "owner"]}>
            <EmployeeProfilePage />
          </Protected>
        }
      />

      <Route
        path="/departments"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <DepartmentListPage />
          </Protected>
        }
      />

      <Route
        path="/payroll/setup"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <PayrollSetupPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/run"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <PayrollRunPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/runs"
        element={<Navigate to="/payroll/run" replace />}
      />
      <Route
        path="/payroll/payslip"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <MyPayslipPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/payment-information"
        element={<Navigate to="/payroll/payslip" replace />}
      />
      <Route
        path="/payroll/documents"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <PayrollDocumentsPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/reimbursements"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <ReimbursementsPage />
          </Protected>
        }
      />

      <Route
        path="/performance"
        element={
          /* Managers run their own team's PIPs here, which the API already
             allows; the page hides the HR-only cycles tab from them. */
          <Protected roles={["hr_admin", "owner", "manager"]}>
            <PerformanceCyclesPage />
          </Protected>
        }
      />
      <Route
        path="/performance/goals"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <MyGoalsPage />
          </Protected>
        }
      />
      <Route
        path="/performance/team-goals"
        element={
          <Protected roles={["hr_admin", "manager", "owner"]}>
            <TeamGoalsPage />
          </Protected>
        }
      />
      <Route
        path="/performance/summaries"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <PerformanceSummariesPage />
          </Protected>
        }
      />
      <Route
        path="/performance/review/:employeeId"
        element={
          <Protected roles={["hr_admin", "manager", "owner"]}>
            <PerformanceReviewPage />
          </Protected>
        }
      />
      <Route
        path="/performance/reviews"
        element={
          <Protected roles={["hr_admin", "manager", "owner"]}>
            <PerformanceReviewPage />
          </Protected>
        }
      />
      <Route
        path="/performance/review"
        element={
          <Protected roles={["hr_admin", "manager", "owner"]}>
            <PerformanceReviewPage />
          </Protected>
        }
      />

      <Route
        path="/projects"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <ProjectsListPage />
          </Protected>
        }
      />
      <Route
        path="/projects/:id"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <ProjectDetailPage />
          </Protected>
        }
      />
      <Route
        path="/timesheets"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <TimesheetsPage />
          </Protected>
        }
      />

      <Route
        path="/settings"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <SettingsLayout><SettingsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/audit-log"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><AuditLogPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/exits/clearance"
        element={
          <Protected roles={["hr_admin", "owner", "manager"]}>
            <ClearanceQueuePage />
          </Protected>
        }
      />
      <Route
        path="/org-chart"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <OrgChartPage />
          </Protected>
        }
      />
      <Route
        path="/settings/security"
        element={
          <Protected roles={[...ALL_COMPANY_ROLES, "super_admin"]}>
            <SettingsLayout><SecurityPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/locations"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><LocationListPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/announcements"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <AnnouncementsPage />
          </Protected>
        }
      />
      <Route
        path="/announcements/new"
        element={
          <Protected roles={["hr_admin", "owner", "manager"]}>
            <PostAnnouncementPage />
          </Protected>
        }
      />
      <Route
        path="/approvals"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <ApprovalInboxPage />
          </Protected>
        }
      />
      <Route
        path="/letters"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <MyLettersPage />
          </Protected>
        }
      />
      <Route
        path="/letters/requests"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <LetterRequestsPage />
          </Protected>
        }
      />
      <Route
        path="/profile/changes"
        element={
          <Protected roles={ALL_COMPANY_ROLES}>
            <MyProfileChangesPage />
          </Protected>
        }
      />
      <Route
        path="/settings/notifications"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><NotificationsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/clearance-checklist"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><ClearanceChecklistPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/overtime"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><OvertimePage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/payroll/raises"
        element={
          <Protected roles={["hr_admin", "owner", "manager"]}>
            <RaisesPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/inputs"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <PayrollInputsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/policies"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><PoliciesPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/import-export"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><ImportExportPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/templates"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><TemplatesPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/approvals"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><ApprovalsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/groups"
        element={
          <Protected roles={["hr_admin", "owner", "manager"]}>
            <SettingsLayout><GroupsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/notice-periods"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><NoticePeriodSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/employee-codes"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><EmployeeCodeSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/profile-changes"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><ProfileChangeSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/exit-reasons"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><ExitReasonSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/attendance"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><AttendanceSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/leave"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><LeaveSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><PayrollSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll-checks"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><PayrollCheckSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/sign-in-policy"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><SignInPolicySettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/company"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><CompanyProfileSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/permissions"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><RolesPermissionsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/locations/new"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><LocationFormPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/locations/:id/edit"
        element={
          <Protected roles={["hr_admin", "owner"]}>
            <SettingsLayout><LocationFormPage /></SettingsLayout>
          </Protected>
        }
      />

      <Route
        path="/workspaces/new"
        element={
          <RequireAuth>
            <CreateWorkspacePage />
          </RequireAuth>
        }
      />

      <Route path="/" element={<RoleDefaultRedirect />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
