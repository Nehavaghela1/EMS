import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Drawer, FormRow } from "../../../shared/ui";
import { DateInput } from "../../../shared/components/DateInput";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate, todayIso } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { updateShiftAssignment, type AssignedShiftDetail } from "../api";

/**
 * The employee's current shift on the profile, with "End assignment" for whoever may change
 * shift assignments (time_leave.shift_assignments, operate, company: the same guard as
 * PUT /shifts/assignments/{id}). Package 25 phase 3, finding 26. Without an assignment the
 * company's default shift applies, and the field says so instead of naming a shift.
 * The server refuses an end that reaches back into a month whose payroll is paid (409).
 */
export function ShiftAssignmentField({
  employeeId,
  assigned,
}: {
  employeeId: string;
  assigned: AssignedShiftDetail | null | undefined;
}) {
  const canEnd = useCan("time_leave.shift_assignments", "operate", "company");
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [endOn, setEndOn] = useState(todayIso());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!assigned) return <span className="text-muted">Company default shift</span>;

  async function end() {
    if (!assigned?.assignment_id) return;
    setBusy(true);
    setError(null);
    try {
      await updateShiftAssignment(assigned.assignment_id, endOn);
      await queryClient.invalidateQueries({ queryKey: ["shift", "assigned", employeeId] });
      setOpen(false);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <span>
        {assigned.shift.name} ({assigned.shift.start_time.slice(0, 5)} - {assigned.shift.end_time.slice(0, 5)})
        {assigned.effective_to ? `, until ${formatDate(assigned.effective_to)}` : ""}
      </span>
      {canEnd && assigned.assignment_id && (
        <button type="button" className="btn btn-ghost btn-xs" onClick={() => setOpen(true)}>
          End assignment
        </button>
      )}
      {open && (
        <Drawer
          open
          onClose={() => setOpen(false)}
          title={`End ${assigned.shift.name}`}
          description={`Assigned from ${formatDate(assigned.effective_from)}. After the last day the company default shift applies.`}
        >
          <div className="flex flex-col gap-3">
            {error && (
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            )}
            <FormRow label="Last day on this shift" htmlFor="shift-end-on">
              <DateInput
                id="shift-end-on"
                value={endOn}
                min={assigned.effective_from}
                onChange={(e) => setEndOn(e.target.value)}
              />
            </FormRow>
            <Button variant="primary" onClick={() => void end()} disabled={busy || !endOn}>
              {busy ? "Ending…" : "End assignment"}
            </Button>
          </div>
        </Drawer>
      )}
    </span>
  );
}
