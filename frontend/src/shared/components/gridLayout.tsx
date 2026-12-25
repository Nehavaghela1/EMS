import { useRef, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import type { ViewLayout } from "../api/savedViews";
import { DEFAULT_LAYOUT, SELECT_COLUMN_WIDTH, clampWidth, frozenOffsets } from "./savedViewRules";

/**
 * Package 20 (O29, O30): how both list tables draw a saved view's layout: stored column
 * widths, the frozen leading columns (sticky while the table scrolls sideways) and the
 * row density. Written once so the two tables cannot drift. Widths and offsets are the
 * person's own pixel values, so they are the one place a table sets a style.
 */

export interface GridSelection<T> {
  isSelected: (row: T) => boolean;
  toggle: (row: T) => void;
  allSelected: boolean;
  someSelected: boolean;
  toggleAll: () => void;
}

export interface GridLayoutProps<T> {
  /** The saved view's layout; the standard layout when left out. */
  layout?: ViewLayout;
  /** Called while a column edge is dragged (or moved with the arrow keys). */
  onResize?: (key: string, px: number) => void;
  /** Row checkboxes for the bulk actions bar. */
  selection?: GridSelection<T>;
  /** The checkbox's accessible name for a row ("Select Asha Rao"). */
  selectLabel?: (row: T) => string;
}

export function gridCells(keys: string[], layout: ViewLayout = DEFAULT_LAYOUT, hasSelect = false) {
  const offsets = frozenOffsets(keys, layout, hasSelect ? SELECT_COLUMN_WIDTH : 0);
  const frozenKeys = Object.keys(offsets);
  const lastFrozen = frozenKeys[frozenKeys.length - 1];
  function cell(key: string): { className: string; style: CSSProperties | undefined } {
    const width = layout.widths[key];
    const left = offsets[key];
    const frozen = left !== undefined;
    const style: CSSProperties = {};
    if (width !== undefined) {
      style.width = width;
      style.minWidth = width;
      style.maxWidth = width;
    } else if (frozen) {
      style.width = 160;
      style.minWidth = 160;
    }
    if (frozen) style.left = left;
    const classes = [frozen ? "grid-frozen" : "", key === lastFrozen ? "grid-frozen-last" : ""].filter(Boolean);
    return { className: classes.join(" "), style: Object.keys(style).length ? style : undefined };
  }
  return {
    tableClass: layout.density === "compact" ? "grid-compact" : "",
    cell,
    selectCell: {
      className: `grid-select${frozenKeys.length ? " grid-frozen" : ""}`,
      style: frozenKeys.length ? ({ left: 0 } as CSSProperties) : undefined,
    },
  };
}

/** A drag handle on a column's right edge; arrow keys move it 16px for keyboard users. */
export function ResizeHandle({
  columnKey,
  label,
  onResize,
}: {
  columnKey: string;
  label: string;
  onResize: (key: string, px: number) => void;
}) {
  const start = useRef<{ x: number; width: number } | null>(null);

  function headerWidth(el: HTMLElement): number {
    return el.parentElement?.getBoundingClientRect().width ?? 0;
  }

  function down(e: PointerEvent<HTMLButtonElement>) {
    e.preventDefault();
    e.stopPropagation();
    start.current = { x: e.clientX, width: headerWidth(e.currentTarget) };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  }
  function move(e: PointerEvent<HTMLButtonElement>) {
    if (!start.current) return;
    onResize(columnKey, clampWidth(start.current.width + e.clientX - start.current.x));
  }
  function up(e: PointerEvent<HTMLButtonElement>) {
    start.current = null;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
  }
  function key(e: KeyboardEvent<HTMLButtonElement>) {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const width = headerWidth(e.currentTarget);
    onResize(columnKey, clampWidth(width + (e.key === "ArrowRight" ? 16 : -16)));
  }

  return (
    <button
      type="button"
      className="grid-resize"
      aria-label={`Resize ${label}`}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onKeyDown={key}
      onClick={(e) => e.stopPropagation()}
    />
  );
}
