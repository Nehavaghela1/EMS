import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, FormRow, Select } from "../../../shared/ui";
import { DateInput } from "../../../shared/components/DateInput";
import { parseApiError, fieldErrorsFromDetails } from "../../../shared/api/errors";
import { listDepartments, listPeopleList, type EmploymentType } from "../../hr/api";
import { listLocations } from "../../identity/api";
import { ManagerCombobox } from "../../hr/components/ManagerCombobox";
import type { CandidateCreateInput, CandidateDetail, CandidateUpdateInput } from "../api";

/**
 * Package 21 (O4): one form for a new candidate and for editing one. The fields are
 * CandidateCreate's; the buddy is offered only when the company's buddy rule is "HR
 * picks one" (box 3), since any other rule refuses it.
 */

const EMPLOYMENT_TYPES: { value: EmploymentType; label: string }[] = [
  { value: "full_time", label: "Full time" },
  { value: "part_time", label: "Part time" },
  { value: "contract", label: "Contract" },
  { value: "intern", label: "Intern" },
  { value: "freelancer", label: "Freelancer" },
];

interface FormState {
  first_name: string;
  last_name: string;
  email: string;
  work_email: string;
  phone: string;
  position: string;
  department_id: string;
  location_id: string;
  designation_id: string;
  employment_type: EmploymentType;
  reporting_manager_id: string;
  buddy_employee_id: string;
  joining_date: string;
}

function initialState(c: CandidateDetail | undefined): FormState {
  return {
    first_name: c?.first_name ?? "",
    last_name: c?.last_name ?? "",
    email: c?.email ?? "",
    work_email: c?.work_email ?? "",
    phone: c?.phone ?? "",
    position: c?.position ?? "",
    department_id: c?.department_id ?? "",
    location_id: c?.location_id ?? "",
    designation_id: c?.designation_id ?? "",
    employment_type: (c?.employment_type as EmploymentType | undefined) ?? "full_time",
    reporting_manager_id: c?.reporting_manager_id ?? "",
    buddy_employee_id: c?.buddy_employee_id ?? "",
    joining_date: c?.joining_date ?? "",
  };
}

const orNull = (v: string) => (v.trim() ? v.trim() : null);

export interface CandidateFormProps {
  candidate?: CandidateDetail;
  /** Offer the buddy picker (the company's buddy rule is "HR picks one"). */
  withBuddy?: boolean;
  submitLabel: string;
  onSubmit: (input: CandidateCreateInput & CandidateUpdateInput) => Promise<void>;
  onCancel: () => void;
}

export function CandidateForm({ candidate, withBuddy = false, submitLabel, onSubmit, onCancel }: CandidateFormProps) {
  const [form, setForm] = useState<FormState>(() => initialState(candidate));
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const departments = useQuery({
    queryKey: ["departments", "all-for-form"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
  });
  const locations = useQuery({ queryKey: ["locations", "all-for-form"], queryFn: () => listLocations() });
  const designations = useQuery({ queryKey: ["people-lists", "designations"], queryFn: () => listPeopleList("designations") });

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const errors: Record<string, string> = {};
    if (!form.first_name.trim()) errors.first_name = "First name is required.";
    if (!form.email.trim()) errors.email = "Email is required.";
    if (!form.joining_date) errors.joining_date = "Joining date is required.";
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const input: CandidateCreateInput & CandidateUpdateInput = {
      first_name: form.first_name.trim(),
      last_name: orNull(form.last_name),
      email: form.email.trim(),
      work_email: orNull(form.work_email),
      phone: orNull(form.phone),
      position: orNull(form.position),
      department_id: orNull(form.department_id),
      location_id: orNull(form.location_id),
      designation_id: orNull(form.designation_id),
      employment_type: form.employment_type,
      reporting_manager_id: orNull(form.reporting_manager_id),
      joining_date: form.joining_date,
    };
    if (withBuddy) input.buddy_employee_id = orNull(form.buddy_employee_id);
    setBusy(true);
    try {
      await onSubmit(input);
    } catch (err) {
      const parsed = parseApiError(err);
      setFieldErrors(fieldErrorsFromDetails(parsed.details));
      setError(parsed.message);
    } finally {
      setBusy(false);
    }
  }

  const activeDesignations = (designations.data ?? []).filter(
    (d) => d.is_active && (!d.department_id || !form.department_id || d.department_id === form.department_id),
  );

  return (
    <form onSubmit={(e) => void submit(e)} noValidate aria-label="Candidate" className="flex flex-col gap-1">
      <FormRow label="First name" htmlFor="cand-first" required error={fieldErrors.first_name}>
        <input id="cand-first" className="input" value={form.first_name} onChange={(e) => set("first_name", e.target.value)} maxLength={100} />
      </FormRow>
      <FormRow label="Last name" htmlFor="cand-last" error={fieldErrors.last_name}>
        <input id="cand-last" className="input" value={form.last_name} onChange={(e) => set("last_name", e.target.value)} maxLength={100} />
      </FormRow>
      <FormRow label="Personal email" htmlFor="cand-email" required error={fieldErrors.email} helpText="The invite goes here.">
        <input id="cand-email" type="email" className="input" value={form.email} onChange={(e) => set("email", e.target.value)} />
      </FormRow>
      <FormRow label="Work email" htmlFor="cand-work-email" error={fieldErrors.work_email}>
        <input id="cand-work-email" type="email" className="input" value={form.work_email} onChange={(e) => set("work_email", e.target.value)} />
      </FormRow>
      <FormRow label="Phone" htmlFor="cand-phone" error={fieldErrors.phone}>
        <input id="cand-phone" className="input" value={form.phone} onChange={(e) => set("phone", e.target.value)} maxLength={20} />
      </FormRow>
      <FormRow label="Joining date" htmlFor="cand-joining" required error={fieldErrors.joining_date}>
        <DateInput id="cand-joining" value={form.joining_date} onChange={(e) => set("joining_date", e.target.value)} />
      </FormRow>
      <FormRow label="Role" htmlFor="cand-position" error={fieldErrors.position}>
        <input id="cand-position" className="input" value={form.position} onChange={(e) => set("position", e.target.value)} maxLength={150} />
      </FormRow>
      <FormRow label="Department" htmlFor="cand-department" error={fieldErrors.department_id}>
        <Select id="cand-department" value={form.department_id} onChange={(e) => set("department_id", e.target.value)}>
          <option value="">No department</option>
          {(departments.data?.items ?? []).map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Designation" htmlFor="cand-designation" error={fieldErrors.designation_id}>
        <Select id="cand-designation" value={form.designation_id} onChange={(e) => set("designation_id", e.target.value)}>
          <option value="">No designation</option>
          {activeDesignations.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Location" htmlFor="cand-location" error={fieldErrors.location_id}>
        <Select id="cand-location" value={form.location_id} onChange={(e) => set("location_id", e.target.value)}>
          <option value="">No location</option>
          {(locations.data ?? []).map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Employment type" htmlFor="cand-type" error={fieldErrors.employment_type}>
        <Select id="cand-type" value={form.employment_type} onChange={(e) => set("employment_type", e.target.value as EmploymentType)}>
          {EMPLOYMENT_TYPES.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Reporting manager" error={fieldErrors.reporting_manager_id}>
        <ManagerCombobox
          value={form.reporting_manager_id}
          onChange={(id) => set("reporting_manager_id", id)}
          initialManagerName={candidate?.reporting_manager_name ?? undefined}
        />
      </FormRow>
      {withBuddy && (
        <FormRow label="Buddy" error={fieldErrors.buddy_employee_id}>
          <ManagerCombobox
            value={form.buddy_employee_id}
            onChange={(id) => set("buddy_employee_id", id)}
            initialManagerName={candidate?.buddy_name ?? undefined}
          />
        </FormRow>
      )}
      {error && (
        <p role="alert" className="m-0 text-caption text-danger">
          {error}
        </p>
      )}
      <div className="flex gap-2 justify-end pt-2">
        <Button type="button" variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? "Saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}
