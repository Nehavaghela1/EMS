import { PageHeader } from "../../../shared/components/PageHeader";
import { LeavePolicyTab } from "../components/LeavePolicyTab";

/** Leave types (work prompt 23): each type's accrual, carry-forward, year-end and
 * eligibility rules, filed under Settings → Leave where an owner looks for them. The
 * same screen that was the "Leave" tab of Policies; fields and behaviour unchanged. */
export function LeaveTypesPage() {
  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader title="Leave types" />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-5xl">
        <LeavePolicyTab />
      </div>
    </div>
  );
}
