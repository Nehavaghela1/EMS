import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Page } from "../api/pagination";
import { listSavedViews, type Criterion, type SavedView, type SavedViewEntity, type ViewLayout } from "../api/savedViews";
import {
  DEFAULT_LAYOUT,
  applyViewColumns,
  applyViewCriteria,
  cellText,
  clampWidth,
  exportCells,
  hasUnsavedChanges,
  selectAllInView,
  selectedInView,
  viewColumnsOf,
  type AppliedView,
} from "./savedViewRules";

/**
 * Package 20: the one way a list screen takes saved views. A screen hands over its
 * columns and rows; it gets back the columns and rows the chosen view shows, the view's
 * layout (widths, frozen columns, density), the selection for the bulk bar, and what the
 * shared `ListHeader` and `BulkActionsBar` need. One line opts a screen in:
 *
 *   const list = useListView({ entity: "payroll_runs", columns, rows, rowKey: (r) => r.id });
 *
 * then `<ListHeader list={list} />` above the table, `<BulkActionsBar list={list} … />`
 * when the screen has bulk actions, and the table gets `list.columns`, `list.rows`,
 * `list.layout` and `list.setWidth`.
 */

export interface ListColumnLike<T> {
  key: string;
  label?: ReactNode;
  header?: ReactNode;
  render: (row: T, index: number) => ReactNode;
}

export interface UseListViewOptions<T, C extends ListColumnLike<T>> {
  entity: SavedViewEntity;
  /** Every column the screen can show, in its standard order. */
  columns: C[];
  /** The rows the screen loaded (undefined while loading). */
  rows: T[] | undefined;
  rowKey: (row: T) => string;
  /** Fields the conditions may test; the columns when left out. */
  fields?: { key: string; label: string }[];
  /** Reads a field as text for the conditions; the cell's own text when left out. */
  readField?: (row: T, field: string) => string;
  /** For a paged list: every row under the screen's current server filters, so an
   * export carries the whole filtered list and not just one page. */
  loadAllRows?: () => Promise<T[]>;
}

export interface LiveState {
  columns: string[];
  criteria: Criterion[];
  layout: ViewLayout;
}

export function applied(view: SavedView): AppliedView {
  return { id: view.id, name: view.name, columns: view.columns, criteria: view.criteria, layout: view.layout ?? DEFAULT_LAYOUT };
}

function liveFrom(view: AppliedView | null, allColumns: string[]): LiveState {
  return {
    columns: view ? [...view.columns] : [...allColumns],
    criteria: view ? [...view.criteria] : [],
    layout: view?.layout ? { ...view.layout, widths: { ...view.layout.widths } } : DEFAULT_LAYOUT,
  };
}

/** The conditions whose field this screen knows; any other is dropped. */
export function knownCriteria(criteria: Criterion[], known: ReadonlySet<string>): Criterion[] {
  return criteria.filter((c) => known.has(c.field));
}

/** O33: the view a person sees first: their own default, else the company default,
 * else the standard view. */
export function startingView(views: SavedView[]): SavedView | null {
  return views.find((v) => v.is_mine && v.is_default) ?? views.find((v) => v.is_company_default) ?? null;
}

export function useListView<T, C extends ListColumnLike<T>>(options: UseListViewOptions<T, C>) {
  const { entity, columns: allColumns, rows, rowKey, fields, readField, loadAllRows } = options;
  const viewsQuery = useQuery({ queryKey: ["saved-views", entity], queryFn: () => listSavedViews(entity) });
  const views = useMemo(() => viewsQuery.data ?? [], [viewsQuery.data]);
  const viewColumns = useMemo(() => viewColumnsOf(allColumns), [allColumns]);
  const allKeys = useMemo(() => viewColumns.map((c) => c.key), [viewColumns]);

  const [saved, setSaved] = useState<AppliedView | null>(null);
  const [live, setLive] = useState<LiveState>(() => liveFrom(null, allKeys));
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const started = useRef(false);

  // The standard view follows the screen's columns until a view is chosen.
  const allKeysSig = allKeys.join("|");
  useEffect(() => {
    if (saved === null) setLive((l) => ({ ...l, columns: allKeysSig === "" ? [] : allKeysSig.split("|") }));
  }, [allKeysSig, saved]);

  const choose = useCallback(
    (view: AppliedView | null) => {
      setSaved(view);
      setLive(liveFrom(view, allKeys));
    },
    [allKeys],
  );

  useEffect(() => {
    if (started.current || !viewsQuery.data) return;
    started.current = true;
    const first = startingView(viewsQuery.data);
    if (first) choose(applied(first));
  }, [viewsQuery.data, choose]);

  // A condition on a field this screen does not have is ignored, so a view can never
  // hide rows by testing something the person cannot see or change here.
  const knownFields = useMemo(() => new Set((fields ?? viewColumns).map((f) => f.key)), [fields, viewColumns]);
  const current: AppliedView = useMemo(
    () => ({
      id: saved?.id ?? "",
      name: saved?.name ?? "",
      columns: live.columns,
      criteria: knownCriteria(live.criteria, knownFields),
      layout: live.layout,
    }),
    [saved, live, knownFields],
  );
  const columns = useMemo(() => applyViewColumns(allColumns, current), [allColumns, current]);
  const read = useMemo(() => readField ?? cellText(allColumns), [readField, allColumns]);
  const shownRows = useMemo(() => applyViewCriteria(rows ?? [], current, read), [rows, current, read]);

  const dirty = hasUnsavedChanges(live, saved, allKeys);

  const selectedRows = useMemo(() => selectedInView(shownRows, selected, rowKey), [shownRows, selected, rowKey]);
  const allSelected = shownRows.length > 0 && selectedRows.length === shownRows.length;

  const setWidth = useCallback((key: string, px: number) => {
    setLive((l) => ({ ...l, layout: { ...l.layout, widths: { ...l.layout.widths, [key]: clampWidth(px) } } }));
  }, []);
  const setLayout = useCallback((patch: Partial<ViewLayout>) => {
    setLive((l) => ({ ...l, layout: { ...l.layout, ...patch } }));
  }, []);
  const reset = useCallback(() => setLive(liveFrom(saved, allKeys)), [saved, allKeys]);
  /** Show columns, conditions and layout without saving them: the header then marks
   * the view as changed (O27) until it is saved or reset. */
  const applyLive = useCallback((next: LiveState) => {
    setLive({ columns: [...next.columns], criteria: next.criteria.filter((c) => c.field !== ""), layout: next.layout });
  }, []);

  const toggle = useCallback((key: string) => {
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);
  const selectAll = useCallback(() => setSelected(selectAllInView(shownRows, rowKey)), [shownRows, rowKey]);
  const clearSelection = useCallback(() => setSelected(new Set()), []);
  const toggleAll = useCallback(() => (allSelected ? clearSelection() : selectAll()), [allSelected, clearSelection, selectAll]);

  /** The export of what is on screen: the shown columns, and every row the view's
   * conditions keep (all pages when the screen can load them). */
  const exportData = useCallback(async () => {
    const source = loadAllRows ? applyViewCriteria(await loadAllRows(), current, read) : shownRows;
    return exportCells(columns, source);
  }, [loadAllRows, current, read, shownRows, columns]);

  return {
    entity,
    views,
    viewsLoading: viewsQuery.isLoading,
    viewColumns,
    fields: fields ?? viewColumns,
    /** The view as saved; null is the standard view. */
    saved,
    /** What is on screen now, saved or not. */
    live,
    dirty,
    choose,
    reset,
    applyLive,
    setWidth,
    setLayout,
    /** The columns to draw, in the view's order. */
    columns,
    /** The rows to draw: the screen's rows that meet the view's conditions. */
    rows: shownRows,
    layout: live.layout,
    selection: {
      keys: selected,
      rows: selectedRows,
      count: selectedRows.length,
      allSelected,
      someSelected: selectedRows.length > 0 && !allSelected,
      isSelected: (row: T) => selected.has(rowKey(row)),
      toggle: (row: T) => toggle(rowKey(row)),
      toggleAll,
      selectAll,
      clear: clearSelection,
    },
    exportData,
  };
}

export type ListView<T> = ReturnType<typeof useListView<T, ListColumnLike<T>>>;

/** What the shared header needs from a list, without the row type. */
export interface ListViewControl {
  entity: SavedViewEntity;
  views: SavedView[];
  viewsLoading: boolean;
  viewColumns: { key: string; label: string }[];
  fields: { key: string; label: string }[];
  saved: AppliedView | null;
  live: LiveState;
  dirty: boolean;
  choose: (view: AppliedView | null) => void;
  reset: () => void;
  applyLive: (next: LiveState) => void;
  setLayout: (patch: Partial<ViewLayout>) => void;
  exportData: () => Promise<{ columns: { key: string; label: string }[]; rows: string[][] }>;
  rows: readonly unknown[];
}

/** What the bulk actions bar needs from a list. */
export interface ListSelection<T> {
  rows: T[];
  selection: {
    rows: T[];
    count: number;
    allSelected: boolean;
    selectAll: () => void;
    clear: () => void;
  };
}

/** Most rows an export gathers from a paged list (the server's export cap). */
export const EXPORT_ROW_CAP = 10_000;

/** For `loadAllRows` on a paged list: every page under the screen's current server
 * filters, 100 at a time, up to the export cap. */
export async function loadEveryPage<T>(fetchPage: (page: number, limit: number) => Promise<Page<T>>): Promise<T[]> {
  const out: T[] = [];
  for (let page = 1; out.length < EXPORT_ROW_CAP; page += 1) {
    const data = await fetchPage(page, 100);
    out.push(...data.items);
    if (!data.has_next || data.items.length === 0) break;
  }
  return out.slice(0, EXPORT_ROW_CAP);
}
