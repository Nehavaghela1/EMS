import type { ReactNode } from "react";
import { EmptyState } from "./EmptyState";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "center" | "right";
  widthClass?: string;
  render: (row: T, index: number) => ReactNode;
}

export interface DataTableProps<T> {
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

  return (
    <div className="w-full overflow-x-auto border border-border rounded-card bg-surface">
      <table className={`w-full border-collapse text-body ${hasWidths ? "table-fixed" : ""}`.trim()}>
        {hasWidths ? (
          <colgroup>
            {columns.map((col) => (
              <col key={col.key} className={col.widthClass} />
            ))}
          </colgroup>
        ) : null}
        <thead>
          <tr className="bg-surface-subtle border-b border-border">
            {columns.map((col) => (
              <th
                key={col.key}
                className={`px-4 py-3 text-label font-medium text-text-secondary whitespace-nowrap ${ALIGN_CLASSES[col.align ?? "left"]}`}
              >
                {col.header}
              </th>
            ))}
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
              {columns.map((col, colIndex) =>
                colIndex === 0 ? (
                  <th
                    key={col.key}
                    scope="row"
                    className={`px-4 py-3 text-body font-normal text-text-primary ${ALIGN_CLASSES[col.align ?? "left"]}`}
                  >
                    {col.render(row, index)}
                  </th>
                ) : (
                  <td
                    key={col.key}
                    className={`px-4 py-3 text-body text-text-primary ${ALIGN_CLASSES[col.align ?? "left"]}`}
                  >
                    {col.render(row, index)}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
