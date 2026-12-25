import type { ReactNode } from "react";
import type { Page } from "../api/pagination";
import { parseApiError } from "../api/errors";
import { EmptyState } from "./EmptyState";
import { ResizeHandle, gridCells, type GridLayoutProps } from "./gridLayout";
import { nodeText } from "./savedViewRules";

export interface DataTableColumn<T> {
  key: string;
  label: ReactNode;
  sortable?: boolean;
  render: (row: T) => ReactNode;
}

interface Props<T> extends GridLayoutProps<T> {
  columns: DataTableColumn<T>[];
  page?: Page<T>;
  isLoading: boolean;
  isError: boolean;
  error?: unknown;
  currentPage: number;
  onPageChange: (page: number) => void;
  sort: string | null;
  onSortChange: (sort: string) => void;
  emptyMessage?: string;
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  onRowDoubleClick?: (row: T) => void;
}

/**
 * One table, reused by every list page (Spec 14.4): search lives outside
 * this component (a `PageHeader` action or a filter bar), this owns sort,
 * pagination, and the four required states — loading, error, empty,
 * content. Consumes the standard `Page[T]` envelope directly, never a
 * client-invented shape.
 */
export function DataTable<T>({
  columns,
  page,
  isLoading,
  isError,
  error,
  currentPage,
  onPageChange,
  sort,
  onSortChange,
  emptyMessage = "Nothing here yet.",
  rowKey,
  onRowClick,
  onRowDoubleClick,
  layout,
  onResize,
  selection,
  selectLabel,
}: Props<T>) {
  const grid = gridCells(
    columns.map((c) => c.key),
    layout,
    !!selection,
  );
  const span = columns.length + (selection ? 1 : 0);
  function headerClick(col: DataTableColumn<T>) {
    if (!col.sortable) return;
    const descending = sort === `-${col.key}`;
    onSortChange(descending ? col.key : `-${col.key}`);
  }

  function sortIndicator(col: DataTableColumn<T>): string {
    if (!col.sortable) return "";
    if (sort === col.key) return " ▲";
    if (sort === `-${col.key}`) return " ▼";
    return "";
  }

  return (
    <div className="stack">
      <div className="table-wrap">
        <table className={`data-table ${grid.tableClass}`.trim()}>
          <thead>
            <tr>
              {selection && (
                <th className={grid.selectCell.className} style={grid.selectCell.style}>
                  <input
                    type="checkbox"
                    aria-label="Select all shown rows"
                    checked={selection.allSelected}
                    ref={(el) => {
                      if (el) el.indeterminate = selection.someSelected;
                    }}
                    onChange={selection.toggleAll}
                  />
                </th>
              )}
              {columns.map((col) => {
                const cell = grid.cell(col.key);
                return (
                  <th
                    key={col.key}
                    className={`grid-th ${col.sortable ? "sortable" : ""} ${cell.className}`.trim()}
                    style={cell.style}
                    onClick={() => headerClick(col)}
                  >
                    {col.label}
                    {sortIndicator(col)}
                    {onResize && <ResizeHandle columnKey={col.key} label={nodeText(col.label) || col.key} onResize={onResize} />}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {isLoading && (
              <tr>
                <td colSpan={span}>
                  <div className="row" style={{ padding: "var(--space-4) 0" }}>
                    <div className="spinner" />
                    <span className="text-muted">Loading…</span>
                  </div>
                </td>
              </tr>
            )}
            {!isLoading && isError && (
              <tr>
                <td colSpan={span}>
                  <div className="alert alert-error" style={{ margin: "var(--space-2) 0" }}>
                    {parseApiError(error).message}
                  </div>
                </td>
              </tr>
            )}
            {!isLoading && !isError && page && page.items.length === 0 && (
              <tr>
                <td colSpan={span}>
                  <EmptyState message={emptyMessage} />
                </td>
              </tr>
            )}
            {!isLoading &&
              !isError &&
              page?.items.map((row) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  onDoubleClick={onRowDoubleClick ? () => onRowDoubleClick(row) : undefined}
                  style={onRowClick || onRowDoubleClick ? { cursor: "pointer" } : undefined}
                  title={onRowDoubleClick ? "Double-click to open details" : undefined}
                >
                  {selection && (
                    <td className={grid.selectCell.className} style={grid.selectCell.style} onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={selectLabel ? selectLabel(row) : "Select row"}
                        checked={selection.isSelected(row)}
                        onChange={() => selection.toggle(row)}
                      />
                    </td>
                  )}
                  {columns.map((col) => {
                    const cell = grid.cell(col.key);
                    return (
                      <td key={col.key} className={cell.className || undefined} style={cell.style}>
                        {col.render(row)}
                      </td>
                    );
                  })}
                </tr>
              ))}
          </tbody>
        </table>
        {!isLoading && !isError && page && page.total > 0 && (
          <div className="pagination">
            <span>
              {page.total} total · page {page.page} of {page.pages}
            </span>
            <button
              className="btn btn-sm"
              disabled={page.page <= 1}
              onClick={() => onPageChange(currentPage - 1)}
            >
              Previous
            </button>
            <button className="btn btn-sm" disabled={!page.has_next} onClick={() => onPageChange(currentPage + 1)}>
              Next
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
