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
import { RateChangesPage } from "../modules/platform/pages/RateChangesPage";
import { PlatformPayrollPage } from "../modules/platform/pages/PlatformPayrollPage";
import { PlatformStatutoryPage } from "../modules/platform/pages/PlatformStatutoryPage";
import { AttendancePage } from "../modules/time_leave/pages/AttendancePage";
import { LeavePage } from "../modules/time_leave/pages/LeavePage";
import { ShiftsPage } from "../modules/time_leave/pages/ShiftsPage";
import { ShiftRosterPage } from "../modules/time_leave/pages/ShiftRosterPage";
import { ShiftViewsPage } from "../modules/time_leave/pages/ShiftViewsPage";
import { AttendanceReportPage } from "../modules/time_leave/pages/AttendanceReportPage";
import { HolidaysPage } from "../modules/time_leave/pages/HolidaysPage";
import { PayrollSetupPage } from "../modules/payroll/pages/PayrollSetupPage";
import { PayrollRunPage } from "../modules/payroll/pages/PayrollRunPage";
import { PayrollDashboardPage } from "../modules/payroll/pages/PayrollDashboardPage";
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
import { ProjectsCorePage } from "../modules/projects/pages/ProjectsCorePage";
import { ClientPortalPage } from "../modules/projects/pages/ClientPortalPage";
import { ProjectsTimePage } from "../modules/projects/pages/ProjectsTimePage";
import { LocationListPage } from "../modules/settings/pages/LocationListPage";
import { LocationFormPage } from "../modules/settings/pages/LocationFormPage";
import { RolesPermissionsPage } from "../modules/settings/pages/RolesPermissionsPage";
import { GroupsPage } from "../modules/settings/pages/GroupsPage";
import { ApprovalsPage } from "../modules/settings/pages/ApprovalsPage";
import { NotificationsPage } from "../modules/settings/pages/NotificationsPage";
import { TemplatesPage } from "../modules/settings/pages/TemplatesPage";
import { ImportExportPage } from "../modules/settings/pages/ImportExportPage";
import { PoliciesPage } from "../modules/settings/pages/PoliciesPage";
import { LeaveTypesPage } from "../modules/settings/pages/LeaveTypesPage";
import { PayrollInputsPage } from "../modules/payroll/pages/PayrollInputsPage";
import { OvertimePage } from "../modules/settings/pages/OvertimePage";
import { PayrollTemplatesPage } from "../modules/settings/pages/PayrollTemplatesPage";
import { SecurityPage } from "../modules/identity/pages/SecurityPage";
import { SettingsLayout } from "../modules/settings/layout/SettingsLayout";
import {
  AttendanceSettings,
  CompanyProfileSettings,
  EmployeeCodeSettings,
  ExitReasonSettings,
  LeaveSettings,
  OptionalHolidaySettings,
  DepartmentRuleSettings,
  NoticePeriodSettings,
  PayrollCheckSettings,
  PayrollPortalSettings,
  PayrollSettings,
  ProfileChangeSettings,
  SignInPolicySettings,
} from "../modules/settings/pages/ModuleSettingsPages";
import { RaisesPage } from "../modules/payroll/pages/RaisesPage";
import { FnFPage } from "../modules/payroll/pages/FnFPage";
import { AuditLogPage } from "../modules/platform/pages/AuditLogPage";
import { AnnouncementsPage } from "../modules/platform/pages/AnnouncementsPage";
import { OrgChartPage } from "../modules/hr/pages/OrgChartPage";
import { ClearanceQueuePage } from "../modules/hr/pages/ClearanceQueuePage";
import { ResignationQueuePage } from "../modules/hr/pages/ResignationQueuePage";
import { CandidatesPage } from "../modules/onboarding/pages/CandidatesPage";
import { NewCandidatePage } from "../modules/onboarding/pages/NewCandidatePage";
import { CandidateRecordPage } from "../modules/onboarding/pages/CandidateRecordPage";
import { InvitesPage } from "../modules/onboarding/pages/InvitesPage";
import { InviteTemplatesPage } from "../modules/onboarding/pages/InviteTemplatesPage";
import { OnboardingTasksPage } from "../modules/onboarding/pages/OnboardingTasksPage";
import { JoinPage } from "../modules/onboarding/pages/JoinPage";
import { ChatPage } from "../modules/chat/pages/ChatPage";
import { AssetsPage } from "../modules/hr/pages/AssetsPage";
import {
  AssetApprovalsPage,
  AssetCategoriesPage,
  AssetDamagePage,
  AssetDepreciationPage,
  MyAssetsPage,
} from "../modules/hr/pages/AssetLifecyclePages";
import { AppraisalTemplatesPage } from "../modules/performance/pages/AppraisalTemplatesPage";
import { MyAppraisalPage } from "../modules/performance/pages/MyAppraisalPage";
import { EvalMethodsPage } from "../modules/performance/pages/EvalMethodsPage";
import { AppraisalCycleListPage } from "../modules/performance/pages/AppraisalCycleListPage";
import { AppraisalCycleDetailPage } from "../modules/performance/pages/AppraisalCycleDetailPage";
import { AppraisalFormPage } from "../modules/performance/pages/AppraisalFormPage";
import { MyReviewsPage } from "../modules/performance/pages/MyReviewsPage";
import { TeamPerformancePage } from "../modules/performance/pages/TeamPerformancePage";
import { ClearanceChecklistPage } from "../modules/settings/pages/ClearanceChecklistPage";
import { PeopleListPage } from "../modules/settings/pages/PeopleListPage";
import { EmployeeFieldsPage } from "../modules/settings/pages/EmployeeFieldsPage";
import { PerformanceSettingsPage } from "../modules/settings/pages/PerformanceSettingsPage";
import { SettingsHomePage } from "../modules/settings/pages/SettingsHomePage";
import { SettingsBoxPage } from "../modules/settings/pages/SettingsBoxPage";
import { MySettingsPage } from "../modules/settings/pages/MySettingsPage";
import { TeamSettingsPage } from "../modules/settings/pages/TeamSettingsPage";
import { HrSettingsPage } from "../modules/settings/pages/HrSettingsPage";
import { AdminSettingsPage } from "../modules/settings/pages/AdminSettingsPage";
import { SupportPage } from "../modules/settings/support/SupportPage";
import { PlatformSupportPage } from "../modules/platform/pages/PlatformSupportPage";
import { ApprovalInboxPage } from "../modules/platform/pages/ApprovalInboxPage";
import { MyProfileChangesPage } from "../modules/hr/pages/MyProfileChangesPage";
import { MyLettersPage } from "../modules/hr/pages/MyLettersPage";
import { LetterRequestsPage } from "../modules/hr/pages/LetterRequestsPage";
import { PostAnnouncementPage } from "../modules/platform/pages/PostAnnouncementPage";
import { RequireAuth } from "../shared/components/RequireAuth";
import { AccessGuard } from "../shared/components/AccessGuard";
import { PublicOnly } from "../shared/components/PublicOnly";
import { NotFoundPage } from "../shared/components/NotFoundPage";
import { ROUTE_ACCESS, canOpen, type RoutePath } from "./routeAccess";
import { AppLayout } from "./AppLayout";

import { useAuth } from "./auth-context";
import { landingPathForRole } from "./role-landing";

/** Composes the three layers every protected page needs, in order: signed in at
 * all (`RequireAuth`) → the shell (`AppLayout`) → may open this screen
 * (`AccessGuard`, from the one table in `routeAccess.ts`). Someone who may not open
 * it sees "You do not have access to this" inside the shell, not a redirect. */
function Protected({ path, children }: { path: RoutePath; children: ReactNode }) {
  return (
    <RequireAuth>
      <AppLayout>
        <AccessGuard rule={ROUTE_ACCESS[path]}>{children}</AccessGuard>
      </AppLayout>
    </RequireAuth>
  );
}

/** Every public route (Spec 14.3 pages 1-4) is wrapped the same way: a
 * signed-in user hitting it is sent to their landing page instead of
 * seeing a form for a session they already have. */
function Public({ children }: { children: ReactNode }) {
  return <PublicOnly>{children}</PublicOnly>;
}

/** `/payroll` opens on the payroll structure first (package 5, fix 1); someone who may
 * not open it lands on the next payroll screen they can, ending at their own payslip. */
const PAYROLL_LANDING = ["/payroll/setup", "/payroll/run", "/payroll/payslip"] as const;

function PayrollHome() {
  const { user } = useAuth();
  const to = PAYROLL_LANDING.find((p) => canOpen(user, p)) ?? "/payroll/payslip";
  return (
    <RequireAuth>
      <Navigate to={to} replace />
    </RequireAuth>
  );
}

function RoleDefaultRedirect() {
  const { user } = useAuth();
  return <Navigate to={user ? landingPathForRole(user.role) : "/login"} replace />;
}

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
      <Route path="/join" element={<JoinPage />} />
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
          <Protected path="/dashboard">
            <DashboardPage />
          </Protected>
        }
      />
      <Route
        path="/admin"
        element={
          <Protected path="/admin">
            <AdminDashboardPage />
          </Protected>
        }
      />
      {/* Platform statistics the console never surfaced. Super admin only:
          these are aggregates across companies, never a company's own data. */}
      <Route
        path="/admin/statutory"
        element={
          <Protected path="/admin/statutory">
            <PlatformStatutoryPage />
          </Protected>
        }
      />
      <Route
        path="/admin/payroll"
        element={
          <Protected path="/admin/payroll">
            <PlatformPayrollPage />
          </Protected>
        }
      />
      <Route
        path="/admin/activity"
        element={
          <Protected path="/admin/activity">
            <PlatformActivityPage />
          </Protected>
        }
      />
      <Route
        path="/admin/rate-changes"
        element={
          <Protected path="/admin/rate-changes">
            <RateChangesPage />
          </Protected>
        }
      />
      <Route
        path="/admin/health"
        element={
          <Protected path="/admin/health">
            <PlatformHealthPage />
          </Protected>
        }
      />
      <Route
        path="/admin/support"
        element={
          <Protected path="/admin/support">
            <PlatformSupportPage />
          </Protected>
        }
      />
      <Route
        path="/settings/support"
        element={
          <Protected path="/settings/support">
            <SupportPage />
          </Protected>
        }
      />

      <Route
        path="/attendance"
        element={
          <Protected path="/attendance">
            <AttendancePage />
          </Protected>
        }
      />
      <Route
        path="/attendance/report"
        element={
          <Protected path="/attendance/report">
            <AttendanceReportPage />
          </Protected>
        }
      />
      <Route
        path="/leaves"
        element={
          <Protected path="/leaves">
            <LeavePage />
          </Protected>
        }
      />
      <Route
        path="/shifts"
        element={
          <Protected path="/shifts">
            <ShiftViewsPage />
          </Protected>
        }
      />
      <Route
        path="/holidays"
        element={
          <Protected path="/holidays">
            <HolidaysPage />
          </Protected>
        }
      />

      <Route
        path="/employees"
        element={
          <Protected path="/employees">
            <EmployeeListPage />
          </Protected>
        }
      />
      <Route
        path="/employees/new"
        element={
          <Protected path="/employees/new">
            <EmployeeFormPage />
          </Protected>
        }
      />
      <Route
        path="/employees/:id/edit"
        element={
          <Protected path="/employees/:id/edit">
            <EmployeeFormPage />
          </Protected>
        }
      />
      <Route
        path="/employees/:id"
        element={
          <Protected path="/employees/:id">
            <EmployeeProfilePage />
          </Protected>
        }
      />
      <Route
        path="/employees/onboarding"
        element={
          <Protected path="/employees/onboarding">
            <CandidatesPage />
          </Protected>
        }
      />
      <Route
        path="/employees/onboarding/new"
        element={
          <Protected path="/employees/onboarding/new">
            <NewCandidatePage />
          </Protected>
        }
      />
      <Route
        path="/employees/onboarding/invites"
        element={
          <Protected path="/employees/onboarding/invites">
            <InvitesPage />
          </Protected>
        }
      />
      <Route
        path="/employees/onboarding/templates"
        element={
          <Protected path="/employees/onboarding/templates">
            <InviteTemplatesPage />
          </Protected>
        }
      />
      <Route
        path="/employees/onboarding/tasks"
        element={
          <Protected path="/employees/onboarding/tasks">
            <OnboardingTasksPage />
          </Protected>
        }
      />
      <Route
        path="/employees/onboarding/:id"
        element={
          <Protected path="/employees/onboarding/:id">
            <CandidateRecordPage />
          </Protected>
        }
      />

      <Route
        path="/departments"
        element={
          <Protected path="/departments">
            <DepartmentListPage />
          </Protected>
        }
      />

      <Route path="/payroll" element={<PayrollHome />} />
      <Route
        path="/payroll/fnf"
        element={
          <Protected path="/payroll/fnf">
            <FnFPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/setup"
        element={
          <Protected path="/payroll/setup">
            <PayrollSetupPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/run"
        element={
          <Protected path="/payroll/run">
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
          <Protected path="/payroll/payslip">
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
          <Protected path="/payroll/documents">
            <PayrollDocumentsPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/reimbursements"
        element={
          <Protected path="/payroll/reimbursements">
            <ReimbursementsPage />
          </Protected>
        }
      />

      <Route
        path="/performance"
        element={
          /* PIPs (managers run their own team's, which the API already allows)
             and, for HR, separations pending decision. Appraisal cycles are run at
             /performance/appraisal-cycles; an old ?template_id= link is forwarded there. */
          <Protected path="/performance">
            <PerformanceCyclesPage />
          </Protected>
        }
      />
      <Route
        path="/performance/goals"
        element={
          <Protected path="/performance/goals">
            <MyGoalsPage />
          </Protected>
        }
      />
      <Route
        path="/performance/team-goals"
        element={
          <Protected path="/performance/team-goals">
            <TeamGoalsPage />
          </Protected>
        }
      />
      <Route
        path="/performance/summaries"
        element={
          <Protected path="/performance/summaries">
            <PerformanceSummariesPage />
          </Protected>
        }
      />
      <Route
        path="/performance/review/:employeeId"
        element={
          <Protected path="/performance/review/:employeeId">
            <PerformanceReviewPage />
          </Protected>
        }
      />
      <Route
        path="/performance/reviews"
        element={
          <Protected path="/performance/reviews">
            <PerformanceReviewPage />
          </Protected>
        }
      />
      {/* The same screen as /performance/reviews (same access rule); nothing links here. */}
      <Route path="/performance/review" element={<Navigate to="/performance/reviews" replace />} />
      <Route
        path="/performance/appraisal-cycles"
        element={
          <Protected path="/performance/appraisal-cycles">
            <AppraisalCycleListPage />
          </Protected>
        }
      />
      <Route
        path="/performance/appraisal-cycles/:id"
        element={
          <Protected path="/performance/appraisal-cycles/:id">
            <AppraisalCycleDetailPage />
          </Protected>
        }
      />
      <Route
        path="/performance/my-reviews"
        element={
          <Protected path="/performance/my-reviews">
            <MyReviewsPage />
          </Protected>
        }
      />
      <Route
        path="/performance/form/:cycleId/:formType/:employeeId"
        element={
          <Protected path="/performance/form/:cycleId/:formType/:employeeId">
            <AppraisalFormPage />
          </Protected>
        }
      />
      <Route
        path="/performance/team"
        element={
          <Protected path="/performance/team">
            <TeamPerformancePage />
          </Protected>
        }
      />

      <Route
        path="/projects"
        element={
          <Protected path="/projects">
            <ProjectsListPage />
          </Protected>
        }
      />
      <Route
        path="/projects/:projectId/workspace"
        element={
          <Protected path="/projects/:projectId/workspace">
            <ProjectsCorePage />
          </Protected>
        }
      />
      <Route
        path="/projects/time"
        element={
          <Protected path="/projects/time">
            <ProjectsTimePage />
          </Protected>
        }
      />
      <Route
        path="/projects/client-portal"
        element={
          <Protected path="/projects/client-portal">
            <ClientPortalPage />
          </Protected>
        }
      />
      <Route
        path="/projects/:id"
        element={
          <Protected path="/projects/:id">
            <ProjectDetailPage />
          </Protected>
        }
      />
      <Route
        path="/timesheets"
        element={
          <Protected path="/timesheets">
            <TimesheetsPage />
          </Protected>
        }
      />

      <Route
        path="/settings"
        element={
          <Protected path="/settings">
            <SettingsHomePage />
          </Protected>
        }
      />
      <Route
        path="/settings/my"
        element={
          <Protected path="/settings/my">
            <MySettingsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/team"
        element={
          <Protected path="/settings/team">
            <TeamSettingsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/hr"
        element={
          <Protected path="/settings/hr">
            <HrSettingsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/admin"
        element={
          <Protected path="/settings/admin">
            <AdminSettingsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/account"
        element={
          <Protected path="/settings/account">
            <SettingsLayout><SettingsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/box/:boxId"
        element={
          <Protected path="/settings/box/:boxId">
            <SettingsBoxPage />
          </Protected>
        }
      />
      <Route
        path="/settings/box/:boxId/:pageId"
        element={
          <Protected path="/settings/box/:boxId/:pageId">
            <SettingsBoxPage />
          </Protected>
        }
      />
      <Route
        path="/settings/audit-log"
        element={
          <Protected path="/settings/audit-log">
            <SettingsLayout><AuditLogPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/exits/resignations"
        element={
          <Protected path="/exits/resignations">
            <ResignationQueuePage />
          </Protected>
        }
      />
      <Route
        path="/exits/clearance"
        element={
          <Protected path="/exits/clearance">
            <ClearanceQueuePage />
          </Protected>
        }
      />
      <Route
        path="/org-chart"
        element={
          <Protected path="/org-chart">
            <OrgChartPage />
          </Protected>
        }
      />
      <Route
        path="/settings/security"
        element={
          <Protected path="/settings/security">
            <SettingsLayout><SecurityPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/locations"
        element={
          <Protected path="/settings/locations">
            <SettingsLayout><LocationListPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/announcements"
        element={
          <Protected path="/announcements">
            <AnnouncementsPage />
          </Protected>
        }
      />
      <Route
        path="/announcements/new"
        element={
          <Protected path="/announcements/new">
            <PostAnnouncementPage />
          </Protected>
        }
      />
      <Route
        path="/approvals"
        element={
          <Protected path="/approvals">
            <ApprovalInboxPage />
          </Protected>
        }
      />
      <Route
        path="/letters"
        element={
          <Protected path="/letters">
            <MyLettersPage />
          </Protected>
        }
      />
      <Route
        path="/letters/requests"
        element={
          <Protected path="/letters/requests">
            <LetterRequestsPage />
          </Protected>
        }
      />
      <Route
        path="/profile/changes"
        element={
          <Protected path="/profile/changes">
            <MyProfileChangesPage />
          </Protected>
        }
      />
      <Route
        path="/settings/notifications"
        element={
          <Protected path="/settings/notifications">
            <SettingsLayout><NotificationsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/performance"
        element={
          <Protected path="/settings/performance">
            <SettingsLayout><PerformanceSettingsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/employee-fields"
        element={
          <Protected path="/settings/employee-fields">
            <SettingsLayout><EmployeeFieldsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/designations"
        element={
          <Protected path="/settings/designations">
            <SettingsLayout><PeopleListPage kind="designations" /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/grades"
        element={
          <Protected path="/settings/grades">
            <SettingsLayout><PeopleListPage kind="grades" /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/employment-types"
        element={
          <Protected path="/settings/employment-types">
            <SettingsLayout><PeopleListPage kind="employment-types" /></SettingsLayout>
          </Protected>
        }
      />
      {/* Pages that also live elsewhere open inside the Settings shell from the Settings
          menu, so the tabs stay on screen (the standalone paths still work). */}
      <Route
        path="/settings/departments"
        element={
          <Protected path="/settings/departments">
            <SettingsLayout><DepartmentListPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/department-rules"
        element={
          <Protected path="/settings/department-rules">
            <SettingsLayout><DepartmentRuleSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/shifts"
        element={
          <Protected path="/settings/shifts">
            <SettingsLayout><ShiftsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/shift-roster"
        element={
          <Protected path="/settings/shift-roster">
            <SettingsLayout><ShiftRosterPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/holidays"
        element={
          <Protected path="/settings/holidays">
            <SettingsLayout><HolidaysPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll-setup"
        element={
          <Protected path="/settings/payroll-setup">
            <SettingsLayout><PayrollSetupPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/chat"
        element={
          <Protected path="/chat">
            <ChatPage />
          </Protected>
        }
      />
      <Route
        path="/assets"
        element={
          <Protected path="/assets">
            <AssetsPage />
          </Protected>
        }
      />
      <Route
        path="/assets/my"
        element={
          <Protected path="/assets/my">
            <MyAssetsPage />
          </Protected>
        }
      />
      <Route
        path="/assets/approvals"
        element={
          <Protected path="/assets/approvals">
            <AssetApprovalsPage />
          </Protected>
        }
      />
      <Route
        path="/assets/categories"
        element={
          <Protected path="/assets/categories">
            <AssetCategoriesPage />
          </Protected>
        }
      />
      <Route
        path="/assets/damage"
        element={
          <Protected path="/assets/damage">
            <AssetDamagePage />
          </Protected>
        }
      />
      <Route
        path="/assets/depreciation"
        element={
          <Protected path="/assets/depreciation">
            <AssetDepreciationPage />
          </Protected>
        }
      />
      <Route
        path="/performance/eval-methods"
        element={
          <Protected path="/performance/eval-methods">
            <EvalMethodsPage />
          </Protected>
        }
      />
      <Route
        path="/performance/templates"
        element={
          <Protected path="/performance/templates">
            <AppraisalTemplatesPage />
          </Protected>
        }
      />
      <Route
        path="/performance/my-appraisal"
        element={
          <Protected path="/performance/my-appraisal">
            <MyAppraisalPage />
          </Protected>
        }
      />
      <Route
        path="/settings/clearance-checklist"
        element={
          <Protected path="/settings/clearance-checklist">
            <SettingsLayout><ClearanceChecklistPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll-templates"
        element={
          <Protected path="/settings/payroll-templates">
            <SettingsLayout><PayrollTemplatesPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll-portal"
        element={
          <Protected path="/settings/payroll-portal">
            <SettingsLayout><PayrollPortalSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/overtime"
        element={
          <Protected path="/settings/overtime">
            <SettingsLayout><OvertimePage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/payroll/raises"
        element={
          <Protected path="/payroll/raises">
            <RaisesPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/dashboard"
        element={
          <Protected path="/payroll/dashboard">
            <PayrollDashboardPage />
          </Protected>
        }
      />
      <Route
        path="/payroll/inputs"
        element={
          <Protected path="/payroll/inputs">
            <PayrollInputsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/policies"
        element={
          <Protected path="/settings/policies">
            <SettingsLayout><PoliciesPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/import-export"
        element={
          <Protected path="/settings/import-export">
            <SettingsLayout><ImportExportPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/templates"
        element={
          <Protected path="/settings/templates">
            <SettingsLayout><TemplatesPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/approvals"
        element={
          <Protected path="/settings/approvals">
            <SettingsLayout><ApprovalsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/groups"
        element={
          <Protected path="/settings/groups">
            <SettingsLayout><GroupsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/notice-periods"
        element={
          <Protected path="/settings/notice-periods">
            <SettingsLayout><NoticePeriodSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/employee-codes"
        element={
          <Protected path="/settings/employee-codes">
            <SettingsLayout><EmployeeCodeSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/profile-changes"
        element={
          <Protected path="/settings/profile-changes">
            <SettingsLayout><ProfileChangeSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/exit-reasons"
        element={
          <Protected path="/settings/exit-reasons">
            <SettingsLayout><ExitReasonSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/attendance"
        element={
          <Protected path="/settings/attendance">
            <SettingsLayout><AttendanceSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/leave-types"
        element={
          <Protected path="/settings/leave-types">
            <SettingsLayout><LeaveTypesPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/leave"
        element={
          <Protected path="/settings/leave">
            <SettingsLayout><LeaveSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/optional-holidays"
        element={
          <Protected path="/settings/optional-holidays">
            <SettingsLayout><OptionalHolidaySettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll"
        element={
          <Protected path="/settings/payroll">
            <SettingsLayout><PayrollSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/payroll-checks"
        element={
          <Protected path="/settings/payroll-checks">
            <SettingsLayout><PayrollCheckSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/sign-in-policy"
        element={
          <Protected path="/settings/sign-in-policy">
            <SettingsLayout><SignInPolicySettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/company"
        element={
          <Protected path="/settings/company">
            <SettingsLayout><CompanyProfileSettings /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/permissions"
        element={
          <Protected path="/settings/permissions">
            <SettingsLayout><RolesPermissionsPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/locations/new"
        element={
          <Protected path="/settings/locations/new">
            <SettingsLayout><LocationFormPage /></SettingsLayout>
          </Protected>
        }
      />
      <Route
        path="/settings/locations/:id/edit"
        element={
          <Protected path="/settings/locations/:id/edit">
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
