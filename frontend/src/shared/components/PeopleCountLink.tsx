import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useCan } from "../../app/useCan";

/** The employee-list filters a count can open (GET /employees query parameters). */
export interface PeopleFilter {
  designation_id?: string;
  grade_id?: string;
  employment_type_id?: string;
  department_id?: string;
}

/**
 * A count of people (UI-02 Job C). Clicking it opens the Employees directory filtered to
 * exactly those people, where each row opens that person's profile. One person or
 * fifty, it behaves the same. Someone who may not open the directory
 * (`hr.employees` at view, the /employees route's rule) sees the count as plain text.
 */
export function PeopleCountLink({
  count,
  filter,
  children,
}: {
  count: number;
  filter: PeopleFilter;
  children?: ReactNode;
}) {
  const canOpenDirectory = useCan("hr.employees", "view", "team");
  const text = children ?? `${count} ${count === 1 ? "person" : "people"}`;
  if (!canOpenDirectory || count <= 0) return <span>{text}</span>;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(filter)) if (v) params.set(k, v);
  return (
    <Link to={`/employees?${params.toString()}`} className="underline-offset-2 hover:underline" title="Show these people">
      {text}
    </Link>
  );
}
