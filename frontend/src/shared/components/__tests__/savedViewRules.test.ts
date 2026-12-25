import { describe, it, expect } from "vitest";
import {
  DEFAULT_LAYOUT,
  applyViewColumns,
  applyViewCriteria,
  clampWidth,
  exportCells,
  frozenOffsets,
  hasUnsavedChanges,
  selectAllInView,
  selectedInView,
  type AppliedView,
} from "../savedViewRules";
import { rowScopesFor } from "../listHeaderRules";
import { knownCriteria, startingView } from "../useListView";
import type { SavedView } from "../../api/savedViews";

interface R {
  id: string;
  name: string;
  dept: string;
}
const cols = [
  { key: "select_checkbox", render: () => "" },
  { key: "name", label: "NAME", render: (r: R) => r.name },
  { key: "dept", label: "Department", render: (r: R) => r.dept },
  { key: "actions", render: () => "" },
];
const rows: R[] = [
  { id: "1", name: "Asha", dept: "Sales" },
  { id: "2", name: "Bala", dept: "Sales" },
  { id: "3", name: "Chen", dept: "Ops" },
];
const key = (r: R) => r.id;

describe("columns and conditions", () => {
  it("keeps pinned columns in place and shows the view's columns in its order", () => {
    const v: AppliedView = { id: "v", name: "v", columns: ["dept", "name"], criteria: [] };
    expect(applyViewColumns(cols, v).map((c) => c.key)).toEqual(["select_checkbox", "dept", "name", "actions"]);
    expect(applyViewColumns(cols, null).map((c) => c.key)).toEqual(cols.map((c) => c.key));
  });

  it("filters rows on every condition (AND)", () => {
    const v: AppliedView = {
      id: "v",
      name: "v",
      columns: [],
      criteria: [
        { field: "dept", operator: "equals", value: "sales" },
        { field: "name", operator: "starts_with", value: "b" },
      ],
    };
    expect(applyViewCriteria(rows, v).map((r) => r.name)).toEqual(["Bala"]);
  });
});

describe("unsaved changes", () => {
  const saved: AppliedView = { id: "v", name: "v", columns: ["name", "dept"], criteria: [], layout: DEFAULT_LAYOUT };
  const live = { columns: ["name", "dept"], criteria: [], layout: DEFAULT_LAYOUT };

  it("is false when nothing differs, for a view and for the standard view", () => {
    expect(hasUnsavedChanges(live, saved, ["name", "dept"])).toBe(false);
    expect(hasUnsavedChanges(live, null, ["name", "dept"])).toBe(false);
  });

  it("is true for each kind of change", () => {
    const all = ["name", "dept"];
    expect(hasUnsavedChanges({ ...live, columns: ["dept", "name"] }, saved, all)).toBe(true);
    expect(hasUnsavedChanges({ ...live, columns: ["name"] }, saved, all)).toBe(true);
    expect(
      hasUnsavedChanges({ ...live, criteria: [{ field: "dept", operator: "equals", value: "x" }] }, saved, all),
    ).toBe(true);
    expect(hasUnsavedChanges({ ...live, layout: { ...DEFAULT_LAYOUT, frozen: 1 } }, saved, all)).toBe(true);
    expect(hasUnsavedChanges({ ...live, layout: { ...DEFAULT_LAYOUT, density: "compact" } }, saved, all)).toBe(true);
    expect(hasUnsavedChanges({ ...live, layout: { ...DEFAULT_LAYOUT, widths: { name: 100 } } }, saved, all)).toBe(true);
    const withWidth = { ...saved, layout: { ...DEFAULT_LAYOUT, widths: { name: 100 } } };
    expect(hasUnsavedChanges({ ...live, layout: { ...DEFAULT_LAYOUT, widths: { name: 120 } } }, withWidth, all)).toBe(true);
    expect(hasUnsavedChanges({ ...live, layout: { ...DEFAULT_LAYOUT, widths: { dept: 100 } } }, withWidth, all)).toBe(true);
    const sameCrit = { ...saved, criteria: [{ field: "dept", operator: "equals" as const, value: "x" }] };
    expect(
      hasUnsavedChanges({ ...live, criteria: [{ field: "dept", operator: "not_equals", value: "x" }] }, sameCrit, all),
    ).toBe(true);
    expect(
      hasUnsavedChanges({ ...live, criteria: [{ field: "name", operator: "equals", value: "x" }] }, sameCrit, all),
    ).toBe(true);
    expect(
      hasUnsavedChanges({ ...live, criteria: [{ field: "dept", operator: "equals", value: "y" }] }, sameCrit, all),
    ).toBe(true);
    expect(
      hasUnsavedChanges({ ...live, criteria: [{ field: "dept", operator: "equals", value: "x" }] }, sameCrit, all),
    ).toBe(false);
  });
});

describe("selection respects the filter", () => {
  it("select all is exactly the shown rows", () => {
    expect([...selectAllInView(rows.slice(0, 2), key)]).toEqual(["1", "2"]);
  });

  it("acts only on selected rows the filter still shows", () => {
    const selected = new Set(["1", "3", "gone"]);
    expect(selectedInView(rows.slice(0, 2), selected, key).map(key)).toEqual(["1"]);
    expect(selectedInView(rows, new Set<string>(), key)).toEqual([]);
  });
});

describe("layout", () => {
  it("clamps widths to 48–800", () => {
    expect(clampWidth(10)).toBe(48);
    expect(clampWidth(48)).toBe(48);
    expect(clampWidth(800)).toBe(800);
    expect(clampWidth(900)).toBe(800);
    expect(clampWidth(120.6)).toBe(121);
  });

  it("offsets frozen columns after the checkbox, with the fallback width when none is set", () => {
    const layout = { widths: { a: 100 }, frozen: 2, density: "comfortable" as const };
    expect(frozenOffsets(["a", "b", "c"], layout, 40)).toEqual({ a: 40, b: 140 });
    expect(frozenOffsets(["b", "a", "c"], layout)).toEqual({ b: 0, a: 160 });
    expect(frozenOffsets(["a"], layout)).toEqual({ a: 0 });
    expect(frozenOffsets(["a", "b"], { ...layout, frozen: 0 })).toEqual({});
    expect(frozenOffsets(["a", "b", "c"], { ...layout, frozen: 5 })).toEqual({ a: 0, b: 100 });
  });
});

describe("export cells", () => {
  it("are the shown columns' labels and cell text, never the pinned columns", () => {
    const shown = applyViewColumns(cols, { id: "v", name: "v", columns: ["dept"], criteria: [] });
    expect(exportCells(shown, rows.slice(0, 1))).toEqual({
      columns: [{ key: "dept", label: "Department" }],
      rows: [["Sales"]],
    });
    expect(exportCells(cols, rows.slice(2)).columns).toEqual([
      { key: "name", label: "Name" },
      { key: "dept", label: "Department" },
    ]);
  });
});

describe("row scopes (O28)", () => {
  it("never offers a scope the grant does not reach", () => {
    expect(rowScopesFor(null)).toEqual([]);
    expect(rowScopesFor("own")).toEqual(["my"]);
    expect(rowScopesFor("team")).toEqual(["my", "team"]);
    expect(rowScopesFor("department")).toEqual(["my", "team"]);
    expect(rowScopesFor("location")).toEqual(["my", "team"]);
    expect(rowScopesFor("company")).toEqual(["my", "team", "org"]);
    expect(rowScopesFor("company", ["my", "org"])).toEqual(["my", "org"]);
    expect(rowScopesFor("own", ["org"])).toEqual([]);
  });
});

describe("starting view (O33)", () => {
  const base: Omit<SavedView, "id" | "name"> = {
    entity: "employees",
    is_default: false,
    is_company_default: false,
    visibility: "everyone",
    columns: ["name"],
    criteria: [],
    layout: DEFAULT_LAYOUT,
    shares: [],
    created_by: "u",
    is_mine: false,
    created_at: "",
    updated_at: "",
  };
  const v = (id: string, extra: Partial<SavedView>): SavedView => ({ ...base, id, name: id, ...extra });

  it("is the person's own default, else the company default, else the standard view", () => {
    const co = v("co", { is_company_default: true });
    const mine = v("mine", { is_mine: true, is_default: true });
    const othersDefault = v("other", { is_default: true });
    expect(startingView([co, mine])?.id).toBe("mine");
    expect(startingView([othersDefault, co])?.id).toBe("co");
    expect(startingView([othersDefault])).toBeNull();
    expect(startingView([])).toBeNull();
  });
});

describe("conditions on unknown fields", () => {
  it("are dropped, so a view from another screen never hides rows", () => {
    const known = new Set(["name", "dept"]);
    const crit = [
      { field: "dept", operator: "equals" as const, value: "Sales" },
      { field: "salary", operator: "is_not_empty" as const, value: "" },
    ];
    expect(knownCriteria(crit, known)).toEqual([crit[0]]);
    expect(knownCriteria([], known)).toEqual([]);
  });
});
