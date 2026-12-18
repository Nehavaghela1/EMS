import { CompanyLocalePage } from "./CompanyLocalePage";

/**
 * One page per module under Settings (10.1): each shows only its own settings, from the
 * same settings registry and the same Save. The sections are defined in CompanyLocalePage.
 */

export const CompanyProfileSettings = () => <CompanyLocalePage sections={["locale"]} />;
export const NoticePeriodSettings = () => (
  <CompanyLocalePage sections={["notice_period"]} showProfile={false} />
);
export const EmployeeCodeSettings = () => (
  <CompanyLocalePage sections={["employee_codes"]} showProfile={false} />
);
export const ProfileChangeSettings = () => (
  <CompanyLocalePage sections={["profile_changes"]} showProfile={false} />
);
export const ExitReasonSettings = () => (
  <CompanyLocalePage sections={["exit"]} showProfile={false} />
);
export const AttendanceSettings = () => (
  <CompanyLocalePage sections={["work_week", "attendance_hours"]} showProfile={false} />
);
export const LeaveSettings = () => <CompanyLocalePage sections={["leave_year"]} showProfile={false} />;
export const DepartmentRuleSettings = () => (
  <CompanyLocalePage keepSectionTitle sections={["departments"]} showProfile={false} />
);
export const OptionalHolidaySettings = () => (
  <CompanyLocalePage sections={["holidays"]} showProfile={false} />
);
export const PayrollSettings = () => (
  <CompanyLocalePage sections={["payroll"]} showProfile={false} />
);
export const PayrollCheckSettings = () => (
  <CompanyLocalePage sections={["payroll_gate"]} showProfile={false} />
);
export const SignInPolicySettings = () => (
  <CompanyLocalePage sections={["security"]} showProfile={false} />
);
export const PayrollPortalSettings = () => (
  <CompanyLocalePage sections={["payroll_portal"]} showProfile={false} />
);
