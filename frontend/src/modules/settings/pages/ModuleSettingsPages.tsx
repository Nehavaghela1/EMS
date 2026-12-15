import { CompanyLocalePage } from "./CompanyLocalePage";

/**
 * One page per module under Settings (10.1): each shows only its own settings, from the
 * same settings registry and the same Save. The sections are defined in CompanyLocalePage.
 */

export const CompanyProfileSettings = () => <CompanyLocalePage title="Profile and locale" sections={["locale"]} />;
export const NoticePeriodSettings = () => (
  <CompanyLocalePage title="Notice periods" sections={["notice_period"]} showProfile={false} />
);
export const EmployeeCodeSettings = () => (
  <CompanyLocalePage title="Employee codes" sections={["employee_codes"]} showProfile={false} />
);
export const ProfileChangeSettings = () => (
  <CompanyLocalePage title="Profile changes" sections={["profile_changes"]} showProfile={false} />
);
export const ExitReasonSettings = () => (
  <CompanyLocalePage title="Exit reasons" sections={["exit"]} showProfile={false} />
);
export const AttendanceSettings = () => (
  <CompanyLocalePage title="Work week and hours" sections={["work_week", "attendance_hours"]} showProfile={false} />
);
export const LeaveSettings = () => <CompanyLocalePage title="Leave year" sections={["leave_year"]} showProfile={false} />;
export const DepartmentRuleSettings = () => (
  <CompanyLocalePage title="Department rules" sections={["departments"]} showProfile={false} />
);
export const OptionalHolidaySettings = () => (
  <CompanyLocalePage title="Optional holidays" sections={["holidays"]} showProfile={false} />
);
export const PayrollSettings = () => (
  <CompanyLocalePage title="Pay basis and raises" sections={["payroll"]} showProfile={false} />
);
export const PayrollCheckSettings = () => (
  <CompanyLocalePage title="Payroll run checks" sections={["payroll_gate"]} showProfile={false} />
);
export const SignInPolicySettings = () => (
  <CompanyLocalePage title="Company sign-in policy" sections={["security"]} showProfile={false} />
);
export const PayrollPortalSettings = () => (
  <CompanyLocalePage title="Employee payroll portal" sections={["payroll_portal"]} showProfile={false} />
);
