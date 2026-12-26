import { useState, type FormEvent } from "react";
import { WEEKDAYS } from "../../settings/engine/format";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../../../shared/components/PageHeader";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { ListHeader } from "../../../shared/components/ListHeader";
import { loadEveryPage, useListView } from "../../../shared/components/useListView";
import { usePagination } from "../../../shared/hooks/usePagination";
import { parseApiError } from "../../../shared/api/errors";
import { useToast } from "../../../app/toast-context";
import { useAuth } from "../../../app/auth-context";
import { listDepartments, listEmployees, type Department } from "../../hr/api";
import { assignShift, assignShiftToDepartment, createShift, deleteShift, listShifts, updateShift, type Shift } from "../api";
import { canGrant } from "../../../app/useCan";

function formatTimeString(timeStr: string): string {
  const parts = timeStr.split(":");
  let hours = parseInt(parts[0], 10);
  const minutes = parts[1] || "00";
  if (isNaN(hours)) return timeStr;
  const ampm = hours >= 12 ? "PM" : "AM";
  hours = hours % 12;
  hours = hours ? hours : 12;
  return `${String(hours).padStart(2, "0")}:${minutes} ${ampm}`;
}

/**
 * The company's shift definitions (Settings → Shift → Shift definitions). Who works which
 * shift is on the Shift schedule (`/shifts`, package 22): list, timeline, calendar and
 * roster grid. The old "My weekly shift schedule" tab here built a schedule in the
 * browser and is gone; a person's own shifts are their row on the schedule.
 */
export function ShiftsPage() {
  const { user } = useAuth();
  const isHr = canGrant(user, "time_leave.shifts", "configure", "company");

  const { page, limit, setPage } = usePagination();
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const shiftsQuery = useQuery({
    queryKey: ["shifts", { page, limit }],
    queryFn: () => listShifts(page, limit),
    placeholderData: (prev) => prev,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "all-for-shifts"],
    queryFn: () => listEmployees({ page: 1, limit: 100 }),
    enabled: isHr,
  });

  const departmentsQuery = useQuery({
    queryKey: ["departments", "all-for-shifts"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
    enabled: isHr,
  });

  const [editing, setEditing] = useState<Shift | "new" | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Shift | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [assigning, setAssigning] = useState<Shift | null>(null);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["shifts"] });
  }

  async function handleDelete() {
    if (!deleteTarget) return;
    setBusy(true);
    setDeleteError(null);
    try {
      await deleteShift(deleteTarget.id);
      notify("Shift deleted.");
      setDeleteTarget(null);
      await refresh();
    } catch (err) {
      setDeleteError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const columns: DataTableColumn<Shift>[] = [
    { key: "name", label: "Name", render: (s) => s.name },
    { key: "start_time", label: "Start", render: (s) => formatTimeString(s.start_time) },
    { key: "end_time", label: "End", render: (s) => formatTimeString(s.end_time) },
    { key: "break_minutes", label: "Break (min)", render: (s) => `${s.break_minutes} min` },
    { key: "night_allowance", label: "Night allowance", render: (s) => s.night_allowance ?? "—" },
    { key: "shift_allowance", label: "Shift allowance / day", render: (s) => s.shift_allowance ?? "—" },
    {
      key: "is_active",
      label: "Status",
      render: (s) => (
        <span className={"badge " + (s.is_active ? "badge-success" : "badge-muted")}>
          {s.is_active ? "Active" : "Inactive"}
        </span>
      ),
    },
    ...(isHr
      ? [
          {
            key: "actions",
            label: "",
            render: (s: Shift) => (
              <div className="row">
                <button className="btn btn-sm" onClick={() => setAssigning(s)}>
                  Assign
                </button>
                <button className="btn btn-sm" onClick={() => setEditing(s)}>
                  Edit
                </button>
                <button className="btn btn-sm btn-danger" onClick={() => setDeleteTarget(s)}>
                  Delete
                </button>
              </div>
            ),
          },
        ]
      : []),
  ];

  const list = useListView({
    entity: "shifts",
    columns,
    rows: shiftsQuery.data?.items,
    rowKey: (s: Shift) => s.id,
    loadAllRows: () => loadEveryPage((p, size) => listShifts(p, size)),
  });

  return (
    <div>
      <PageHeader
        action={
          isHr ? (
            <button className="btn btn-primary" onClick={() => setEditing("new")}>
              + New shift
            </button>
          ) : undefined
        }
      />
      <p className="text-muted mb-3">
        The shifts your company works. See who is on each shift on the{" "}
        <Link to="/shifts">Shift schedule</Link>.
      </p>

      {editing && (
        <ShiftForm
          initial={editing === "new" ? null : editing}
          onDone={async () => {
            setEditing(null);
            await refresh();
          }}
          onCancel={() => setEditing(null)}
        />
      )}

      <ListHeader list={list} />
      <DataTable
        columns={list.columns}
        page={shiftsQuery.data ? { ...shiftsQuery.data, items: list.rows } : undefined}
        layout={list.layout}
        onResize={list.setWidth}
        isLoading={shiftsQuery.isLoading}
        isError={shiftsQuery.isError}
        error={shiftsQuery.error}
        currentPage={page}
        onPageChange={setPage}
        sort={null}
        onSortChange={() => { }}
        emptyMessage="No shifts configured yet."
        rowKey={(s) => s.id}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete shift?"
        message={deleteError ?? "Blocked if any assignment currently covers today."}
        confirmLabel="Delete"
        danger
        busy={busy}
        onConfirm={handleDelete}
        onCancel={() => {
          setDeleteTarget(null);
          setDeleteError(null);
        }}
      />

      {assigning && (
        <AssignDialog
          shift={assigning}
          employees={employeesQuery.data?.items ?? []}
          departments={departmentsQuery.data?.items ?? []}
          onClose={() => setAssigning(null)}
        />
      )}
    </div>
  );
}


function ShiftForm({
  initial,
  onDone,
  onCancel,
}: {
  initial: Shift | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const { notify } = useToast();
  const [name, setName] = useState(initial?.name ?? "");
  const [startTime, setStartTime] = useState(initial?.start_time.slice(0, 5) ?? "09:00");
  const [endTime, setEndTime] = useState(initial?.end_time.slice(0, 5) ?? "18:00");
  const [breakMinutes, setBreakMinutes] = useState(String(initial?.break_minutes ?? 60));
  const [nightAllowance, setNightAllowance] = useState(initial?.night_allowance ?? "0");
  const [shiftAllowance, setShiftAllowance] = useState(initial?.shift_allowance ?? "0");
  // Per-shift rules (package 25 phase 3). Blank = the company's own value applies.
  const minutes = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));
  const [marginBefore, setMarginBefore] = useState(minutes(initial?.margin_before_minutes));
  const [marginAfter, setMarginAfter] = useState(minutes(initial?.margin_after_minutes));
  const [autoCheckout, setAutoCheckout] = useState(minutes(initial?.auto_checkout_after_minutes));
  const [ownWeekend, setOwnWeekend] = useState(Boolean(initial?.weekend_days));
  const [weekend, setWeekend] = useState<number[]>(initial?.weekend_days ?? [6, 7]);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError("Name is required.");
      return;
    }
    if (ownWeekend && (weekend.length === 0 || weekend.length === 7)) {
      setError("Pick between one and six weekend days, or use the company weekend.");
      return;
    }
    setSubmitting(true);
    try {
      const payload = {
        name: name.trim(),
        start_time: `${startTime}:00`,
        end_time: `${endTime}:00`,
        break_minutes: Number(breakMinutes) || 0,
        night_allowance: nightAllowance || "0",
        shift_allowance: shiftAllowance || "0",
        margin_before_minutes: marginBefore.trim() === "" ? null : Number(marginBefore),
        margin_after_minutes: marginAfter.trim() === "" ? null : Number(marginAfter),
        auto_checkout_after_minutes: autoCheckout.trim() === "" ? null : Number(autoCheckout),
        weekend_days: ownWeekend ? weekend : null,
      };
      if (initial) {
        await updateShift(initial.id, payload);
        notify("Shift updated.");
      } else {
        await createShift(payload);
        notify("Shift created.");
      }
      onDone();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="card stack mb-4" onSubmit={handleSubmit} style={{ maxWidth: 480 }}>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="field">
        <label>Name</label>
        <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
      </div>
      <div className="form-grid">
        <div className="field">
          <label>Start time</label>
          <input type="time" value={startTime} onChange={(e) => setStartTime(e.target.value)} />
        </div>
        <div className="field">
          <label>End time</label>
          <input type="time" value={endTime} onChange={(e) => setEndTime(e.target.value)} />
        </div>
        <div className="field">
          <label>Break (minutes)</label>
          <input type="number" min={0} value={breakMinutes} onChange={(e) => setBreakMinutes(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="shift-night-allowance">Night allowance / day</label>
          <input id="shift-night-allowance" inputMode="decimal" value={nightAllowance} onChange={(e) => setNightAllowance(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="shift-allowance">Shift allowance / day</label>
          <input id="shift-allowance" inputMode="decimal" value={shiftAllowance} onChange={(e) => setShiftAllowance(e.target.value)} />
          <p className="text-xs text-slate-500 mt-1">Paid for each day worked on this shift, on the payslip as shift pay.</p>
        </div>
        <div className="field">
          <label htmlFor="shift-margin-before">Early punch allowed (minutes)</label>
          <input id="shift-margin-before" type="number" min={0} max={720} placeholder="Company default" value={marginBefore} onChange={(e) => setMarginBefore(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="shift-margin-after">Late punch-out allowed (minutes)</label>
          <input id="shift-margin-after" type="number" min={0} max={720} placeholder="Company default" value={marginAfter} onChange={(e) => setMarginAfter(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="shift-auto-checkout">Auto check-out after shift end (minutes)</label>
          <input id="shift-auto-checkout" type="number" min={0} max={720} placeholder="Company default" value={autoCheckout} onChange={(e) => setAutoCheckout(e.target.value)} />
        </div>
      </div>
      <p className="text-xs text-slate-500">Leave a minutes box empty to use the company's attendance setting.</p>
      <fieldset className="field">
        <legend>Weekend</legend>
        <label className="row">
          <input type="checkbox" checked={ownWeekend} onChange={(e) => setOwnWeekend(e.target.checked)} />
          This shift has its own weekend
        </label>
        {ownWeekend ? (
          <div className="row" role="group" aria-label="Weekend days">
            {WEEKDAYS.map((label, i) => {
              const day = i + 1;
              return (
                <label key={label} className="row">
                  <input
                    type="checkbox"
                    checked={weekend.includes(day)}
                    onChange={(e) =>
                      setWeekend(e.target.checked ? [...weekend, day].sort() : weekend.filter((d) => d !== day))
                    }
                  />
                  {label.slice(0, 3)}
                </label>
              );
            })}
          </div>
        ) : (
          <p className="text-xs text-slate-500">The company weekend applies. A shift weekend changes working days, so it also changes loss-of-pay.</p>
        )}
      </fieldset>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={submitting}>
          {submitting ? "Saving…" : initial ? "Save changes" : "Create shift"}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function AssignDialog({
  shift,
  employees,
  departments,
  onClose,
}: {
  shift: Shift;
  employees: { id: string; first_name: string; last_name: string | null; department_id?: string | null }[];
  departments: Department[];
  onClose: () => void;
}) {
  const { notify } = useToast();
  const [assignMode, setAssignMode] = useState<"individual" | "department" | "bulk">("individual");
  const [employeeId, setEmployeeId] = useState("");
  const [selectedDepartmentId, setSelectedDepartmentId] = useState("");
  const [selectedEmpIds, setSelectedEmpIds] = useState<string[]>([]);
  const [effectiveFrom, setEffectiveFrom] = useState(new Date().toISOString().slice(0, 10));
  const [effectiveTo, setEffectiveTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Target employees based on mode
  const targetEmployees =
    assignMode === "individual"
      ? employees.filter((e) => e.id === employeeId)
      : assignMode === "department"
        ? employees.filter((e) => e.department_id === selectedDepartmentId)
        : employees.filter((e) => selectedEmpIds.includes(e.id));

  async function handleSubmit() {
    setError(null);
    if (!effectiveFrom) {
      setError("An effective start date is required.");
      return;
    }

    let empList: string[] = [];
    if (assignMode === "individual") {
      if (!employeeId) {
        setError("Please select an employee.");
        return;
      }
      empList = [employeeId];
    } else if (assignMode === "department") {
      if (!selectedDepartmentId) {
        setError("Please select a department.");
        return;
      }
      // The server picks the department's active people and skips anyone who already has a
      // shift on those dates (package 25 phase 3). It used to be worked out here from a
      // partly loaded employee list, one request per person.
      setSubmitting(true);
      try {
        const result = await assignShiftToDepartment(shift.id, {
          department_id: selectedDepartmentId,
          effective_from: effectiveFrom,
          effective_to: effectiveTo || undefined,
        });
        const skipped = result.skipped.length;
        notify(
          `Shift "${shift.name}" assigned to ${result.assigned.length} employee(s)` +
            (skipped ? `; ${skipped} skipped because they already have a shift on those dates.` : "."),
        );
        onClose();
      } catch (err) {
        setError(parseApiError(err).message);
      } finally {
        setSubmitting(false);
      }
      return;
    } else if (assignMode === "bulk") {
      if (selectedEmpIds.length === 0) {
        setError("Please select at least one employee.");
        return;
      }
      empList = selectedEmpIds;
    }

    setSubmitting(true);
    try {
      // Assign shift to all target employees
      await Promise.all(
        empList.map((eid) =>
          assignShift(shift.id, {
            employee_id: eid,
            effective_from: effectiveFrom,
            effective_to: effectiveTo || undefined,
          })
        )
      );
      notify(`Shift "${shift.name}" assigned to ${empList.length} employee(s).`);
      onClose();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal stack" onClick={(e) => e.stopPropagation()} style={{ maxWidth: "520px" }}>
        <div className="modal-header" style={{ marginBottom: "var(--space-2)" }}>
          <h3>Assign "{shift.name}" Shift</h3>
          <button
            type="button"
            className="modal-close-btn"
            onClick={onClose}
            disabled={submitting}
            title="Close"
          >
            ✕
          </button>
        </div>
        {error && <div className="alert alert-error">{error}</div>}

        {/* Assignment Mode Switcher */}
        <div className="field">
          <label>Assignment Scope</label>
          <div style={{ display: "flex", gap: "6px" }}>
            <button
              type="button"
              className={`btn btn-sm ${assignMode === "individual" ? "btn-primary" : "btn-outline"}`}
              onClick={() => setAssignMode("individual")}
            >
              👤 Individual
            </button>
            <button
              type="button"
              className={`btn btn-sm ${assignMode === "department" ? "btn-primary" : "btn-outline"}`}
              onClick={() => setAssignMode("department")}
            >
              🏢 By Department
            </button>
            <button
              type="button"
              className={`btn btn-sm ${assignMode === "bulk" ? "btn-primary" : "btn-outline"}`}
              onClick={() => setAssignMode("bulk")}
            >
              👥 Bulk Select ({selectedEmpIds.length})
            </button>
          </div>
        </div>

        {/* Individual Picker */}
        {assignMode === "individual" && (
          <div className="field">
            <label>Employee *</label>
            <select value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} required>
              <option value="">— Select Employee —</option>
              {employees.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.first_name}
                  {e.last_name ? ` ${e.last_name}` : ""}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Department Picker */}
        {assignMode === "department" && (
          <div className="field">
            <label>Select Department *</label>
            <select
              value={selectedDepartmentId}
              onChange={(e) => setSelectedDepartmentId(e.target.value)}
              required
            >
              <option value="">— Select Department —</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.employee_count} staff)
                </option>
              ))}
            </select>
            {selectedDepartmentId && (
              <span className="field-hint">
                Will apply to {targetEmployees.length} employee(s) currently in this department.
              </span>
            )}
          </div>
        )}

        {/* Bulk Checkbox List */}
        {assignMode === "bulk" && (
          <div className="field">
            <div className="row-between mb-1">
              <label>Select Employees</label>
              <button
                type="button"
                className="btn btn-ghost btn-xs"
                onClick={() => {
                  if (selectedEmpIds.length === employees.length) {
                    setSelectedEmpIds([]);
                  } else {
                    setSelectedEmpIds(employees.map((e) => e.id));
                  }
                }}
              >
                {selectedEmpIds.length === employees.length ? "Deselect All" : "Select All"}
              </button>
            </div>
            <div
              style={{
                maxHeight: "160px",
                overflowY: "auto",
                border: "1px solid var(--color-border, #e2e8f0)",
                borderRadius: "6px",
                padding: "8px",
              }}
            >
              {employees.map((e) => {
                const checked = selectedEmpIds.includes(e.id);
                return (
                  <label
                    key={e.id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: "8px",
                      padding: "4px 6px",
                      borderRadius: "4px",
                      cursor: "pointer",
                      backgroundColor: checked ? "#eff6ff" : "transparent",
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(evt) => {
                        if (evt.target.checked) {
                          setSelectedEmpIds((prev) => [...prev, e.id]);
                        } else {
                          setSelectedEmpIds((prev) => prev.filter((id) => id !== e.id));
                        }
                      }}
                    />
                    <span style={{ fontSize: "0.85rem" }}>
                      {e.first_name} {e.last_name || ""}
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        <div className="form-grid">
          <div className="field">
            <label>Effective from *</label>
            <input type="date" value={effectiveFrom} onChange={(e) => setEffectiveFrom(e.target.value)} required />
          </div>
          <div className="field">
            <label>Effective to (optional)</label>
            <input type="date" value={effectiveTo} min={effectiveFrom || undefined} onChange={(e) => setEffectiveTo(e.target.value)} />
          </div>
        </div>

        <div className="row-end mt-4">
          <button className="btn" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button className="btn btn-primary" onClick={handleSubmit} disabled={submitting}>
            {submitting ? "Assigning…" : "Confirm & Assign"}
          </button>
        </div>
      </div>
    </div>
  );
}
