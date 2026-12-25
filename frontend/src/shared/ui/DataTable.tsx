import type { ReactNode } from "react";
import { EmptyState } from "./EmptyState";
import { ResizeHandle, gridCells, type GridLayoutProps } from "../components/gridLayout";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "center" | "right";
  widthClass?: string;
  render: (row: T, index: number) => ReactNode;
}

export interface DataTableProps<T> extends GridLayoutProps<T> {
  columns: DataTableColumn<T>[];
  rows: T[];
  rowKey: (row: T, index: number) => string;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: ReactNode;
  onRowClick?: (row: T) => void;
}

const ALIGN_CLASSES: Record<"left" | "center" | "right", string> = {
  left: "text-left",
  center: "text-center",
  right: "text-right",
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  emptyTitle = "No items found",
  emptyDescription,
  emptyAction,
  onRowClick,
  layout,
  onResize,
  selection,
  selectLabel,
}: DataTableProps<T>) {
  if (rows.length === 0) {
    return (
      <EmptyState
        title={emptyTitle}
        description={emptyDescription}
        action={emptyAction}
      />
    );
  }

  const hasWidths = columns.some((c) => Boolean(c.widthClass));
  const grid = gridCells(
    columns.map((c) => c.key),
    layout,
    !!selection,
  );
  const compact = layout?.density === "compact";
  const pad = compact ? "px-4 py-1" : "px-4 py-3";

  return (
    <div className="w-full overflow-x-auto border border-border rounded-card bg-surface">
      <table className={`w-full border-collapse text-body ${hasWidths ? "table-fixed" : ""}`.trim()}>
        {hasWidths ? (
          <colgroup>
            {selection ? <col className="w-10" /> : null}
            {columns.map((col) => (
              <col key={col.key} className={col.widthClass} />
            ))}
          </colgroup>
        ) : null}
        <thead>
          <tr className="bg-surface-subtle border-b border-border">
            {selection && (
              <th className={`${pad} ${grid.selectCell.className}`} style={grid.selectCell.style}>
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
                  style={cell.style}
                  className={`grid-th ${pad} text-label font-medium text-text-secondary whitespace-nowrap ${ALIGN_CLASSES[col.align ?? "left"]} ${cell.className}`.trim()}
                >
                  {col.header}
                  {onResize && <ResizeHandle columnKey={col.key} label={col.header || col.key} onResize={onResize} />}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={rowKey(row, index)}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={`border-b border-border last:border-b-0 hover:bg-surface-subtle transition-colors ${
                onRowClick ? "cursor-pointer" : ""
              }`.trim()}
            >
              {selection && (
                <td className={`${pad} ${grid.selectCell.className}`} style={grid.selectCell.style} onClick={(e) => e.stopPropagation()}>
                  <input
                    type="checkbox"
                    aria-label={selectLabel ? selectLabel(row) : "Select row"}
                    checked={selection.isSelected(row)}
                    onChange={() => selection.toggle(row)}
                  />
                </td>
              )}
              {columns.map((col, colIndex) => {
                const cell = grid.cell(col.key);
                return colIndex === 0 ? (
                  <th
                    key={col.key}
                    scope="row"
                    style={cell.style}
                    className={`${pad} text-body font-normal text-text-primary ${ALIGN_CLASSES[col.align ?? "left"]} ${cell.className}`.trim()}
                  >
                    {col.render(row, index)}
                  </th>
                ) : (
                  <td
                    key={col.key}
                    style={cell.style}
                    className={`${pad} text-body text-text-primary ${ALIGN_CLASSES[col.align ?? "left"]} ${cell.className}`.trim()}
                  >
                    {col.render(row, index)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
