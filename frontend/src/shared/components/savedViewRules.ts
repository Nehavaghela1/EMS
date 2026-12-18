import { isValidElement, type ReactNode } from "react";
import type { Criterion, CriterionOperator } from "../api/savedViews";

/** What a list screen does with the view the person picked: its columns, in order, and
 * the conditions every shown row must meet. `null` is the screen's standard view. */
export interface AppliedView {
  id: string;
  name: string;
  columns: string[];
  criteria: Criterion[];
}

export const OPERATORS: { value: CriterionOperator; label: string; needsValue: boolean }[] = [
  { value: "equals", label: "is", needsValue: true },
  { value: "not_equals", label: "is not", needsValue: true },
  { value: "contains", label: "contains", needsValue: true },
  { value: "starts_with", label: "starts with", needsValue: true },
  { value: "greater_than", label: "is greater than", needsValue: true },
  { value: "less_than", label: "is less than", needsValue: true },
  { value: "is_empty", label: "is empty", needsValue: false },
  { value: "is_not_empty", label: "is not empty", needsValue: false },
];

/** Columns a view never hides or moves: the row checkbox and the row's action buttons. */
export const PINNED_COLUMNS = ["select_checkbox", "actions"];

interface AnyColumn<T> {
  key: string;
  label?: ReactNode;
  header?: ReactNode;
  render: (row: T, index: number) => ReactNode;
}

/** The text a React node shows, without rendering it (plain elements and text). */
export function nodeText(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number" || typeof node === "bigint") return String(node);
  if (Array.isArray(node)) return node.map(nodeText).join("");
  if (isValidElement(node)) return nodeText((node.props as { children?: ReactNode }).children);
  return "";
}

function readable(label: string): string {
  return label === label.toUpperCase() ? label.charAt(0) + label.slice(1).toLowerCase() : label;
}

/** The columns a person may pick for a view: every column but the pinned ones, by name. */
export function viewColumnsOf<T>(columns: AnyColumn<T>[]): { key: string; label: string }[] {
  return columns
    .filter((c) => !PINNED_COLUMNS.includes(c.key))
    .map((c) => ({ key: c.key, label: readable(nodeText(c.label ?? c.header).trim() || c.key) }));
}

/** Reads a field as the text its column shows, so "Department is Sales" tests what the
 * person sees in that column. */
export function cellText<T>(columns: AnyColumn<T>[]): (row: T, field: string) => string {
  return (row, field) => {
    const col = columns.find((c) => c.key === field);
    return col ? nodeText(col.render(row, 0)) : fieldText(row, field);
  };
}

/** The screen's columns as the view lists them: only the chosen keys, in the view's
 * order, with the pinned columns kept where they were. With no view (or a view naming
 * no known column) every column shows. */
export function applyViewColumns<C extends { key: string }>(columns: C[], view: AppliedView | null): C[] {
  if (!view) return columns;
  const byKey = new Map(columns.map((c) => [c.key, c]));
  const picked = view.columns
    .filter((k) => !PINNED_COLUMNS.includes(k))
    .map((k) => byKey.get(k))
    .filter((c): c is C => !!c);
  if (picked.length === 0) return columns;
  const firstFree = columns.findIndex((c) => !PINNED_COLUMNS.includes(c.key));
  const lead = columns.filter((c, i) => PINNED_COLUMNS.includes(c.key) && i < firstFree);
  const tail = columns.filter((c, i) => PINNED_COLUMNS.includes(c.key) && i > firstFree);
  return [...lead, ...picked, ...tail];
}

function compare(a: string, b: string): number {
  const x = Number(a);
  const y = Number(b);
  if (a.trim() !== "" && b.trim() !== "" && !Number.isNaN(x) && !Number.isNaN(y)) return x - y;
  return a.localeCompare(b);
}

function meets(raw: string, c: Criterion): boolean {
  const value = raw.trim().toLowerCase();
  const wanted = c.value.trim().toLowerCase();
  switch (c.operator) {
    case "equals":
      return value === wanted;
    case "not_equals":
      return value !== wanted;
    case "contains":
      return value.includes(wanted);
    case "starts_with":
      return value.startsWith(wanted);
    case "greater_than":
      return compare(value, wanted) > 0;
    case "less_than":
      return compare(value, wanted) < 0;
    case "is_empty":
      return value === "";
    case "is_not_empty":
      return value !== "";
  }
}

/** Whether one row meets every condition (AND). `valueOf` reads a field as text. */
export function matchesCriteria<T>(row: T, criteria: Criterion[], valueOf: (row: T, field: string) => string): boolean {
  return criteria.every((c) => meets(valueOf(row, c.field), c));
}

/** The default field reader: the row's own property, as text. */
export function fieldText<T>(row: T, field: string): string {
  const v = (row as Record<string, unknown>)[field];
  if (v === null || v === undefined) return "";
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

/** Rows that meet the view's conditions; every row with no view. */
export function applyViewCriteria<T>(
  rows: T[],
  view: AppliedView | null,
  valueOf: (row: T, field: string) => string = fieldText,
): T[] {
  if (!view || view.criteria.length === 0) return rows;
  return rows.filter((r) => matchesCriteria(r, view.criteria, valueOf));
}
