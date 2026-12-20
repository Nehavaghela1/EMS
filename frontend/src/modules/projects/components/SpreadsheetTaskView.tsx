import { useState, useCallback, type KeyboardEvent, type ClipboardEvent } from "react";

export interface SpreadsheetTaskRow {
  id: string;
  title: string;
  status: string;
  priority: string;
  completion_pct: number;
  start_date?: string | null;
  due_date?: string | null;
}

interface ColumnDef {
  key: keyof SpreadsheetTaskRow;
  label: string;
}

const DEFAULT_COLUMNS: ColumnDef[] = [
  { key: "title", label: "Title" },
  { key: "status", label: "Status" },
  { key: "priority", label: "Priority" },
  { key: "completion_pct", label: "Completion %" },
  { key: "start_date", label: "Start Date" },
  { key: "due_date", label: "Due Date" },
];

interface Props {
  rows: SpreadsheetTaskRow[];
  onCommitCell: (taskId: string, field: keyof SpreadsheetTaskRow, value: string) => Promise<void>;
}

export function SpreadsheetTaskView({ rows, onCommitCell }: Props) {
  const [columns, setColumns] = useState<ColumnDef[]>(DEFAULT_COLUMNS);
  const [activeCell, setActiveCell] = useState<{ row: number; col: number } | null>(null);
  const [draft, setDraft] = useState<string>("");
  const [undoStack, setUndoStack] = useState<
    Array<{ taskId: string; field: keyof SpreadsheetTaskRow; prev: string }>
  >([]);
  const [error, setError] = useState<string | null>(null);

  const startEdit = useCallback(
    (r: number, c: number) => {
      const col = columns[c];
      const row = rows[r];
      if (!col || !row) return;
      setActiveCell({ row: r, col: c });
      setDraft(String(row[col.key] ?? ""));
      setError(null);
    },
    [columns, rows]
  );

  const commitCurrent = useCallback(async () => {
    if (!activeCell) return;
    const row = rows[activeCell.row];
    const col = columns[activeCell.col];
    if (!row || !col) return;
    const prev = String(row[col.key] ?? "");
    if (draft !== prev) {
      try {
        await onCommitCell(row.id, col.key, draft);
        setUndoStack((s) => [...s, { taskId: row.id, field: col.key, prev }]);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Validation failed");
        return false;
      }
    }
    return true;
  }, [activeCell, columns, draft, onCommitCell, rows]);

  const handleKeyDown = async (e: KeyboardEvent<HTMLInputElement>) => {
    if (!activeCell) return;
    if (e.key === "Escape") {
      e.preventDefault();
      setActiveCell(null);
      setError(null);
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      const ok = await commitCurrent();
      if (ok) {
        const nextRow = Math.min(rows.length - 1, activeCell.row + 1);
        startEdit(nextRow, activeCell.col);
      }
      return;
    }
    if (e.key === "Tab") {
      e.preventDefault();
      const ok = await commitCurrent();
      if (ok) {
        const nextCol = (activeCell.col + 1) % columns.length;
        startEdit(activeCell.row, nextCol);
      }
    }
  };

  const handlePaste = async (e: ClipboardEvent<HTMLTableElement>) => {
    if (!activeCell) return;
    const text = e.clipboardData.getData("text/plain");
    if (!text.includes("\t") && !text.includes("\n")) return;
    e.preventDefault();
    const lines = text.trim().split(/\r?\n/).map((l) => l.split("\t"));
    for (let rOff = 0; rOff < lines.length; rOff++) {
      const targetRow = rows[activeCell.row + rOff];
      if (!targetRow) break;
      for (let cOff = 0; cOff < lines[rOff].length; cOff++) {
        const targetCol = columns[activeCell.col + cOff];
        if (!targetCol) break;
        await onCommitCell(targetRow.id, targetCol.key, lines[rOff][cOff]);
      }
    }
  };

  const handleUndo = async () => {
    const last = undoStack[undoStack.length - 1];
    if (!last) return;
    await onCommitCell(last.taskId, last.field, last.prev);
    setUndoStack((s) => s.slice(0, -1));
  };

  const moveColumn = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= columns.length) return;
    const copy = [...columns];
    const [item] = copy.splice(idx, 1);
    copy.splice(target, 0, item);
    setColumns(copy);
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs text-slate-500">
          Enter commits &amp; moves down · Tab moves right · Escape cancels
        </span>
        <button
          type="button"
          onClick={handleUndo}
          disabled={undoStack.length === 0}
          className="rounded border px-2 py-1 text-xs disabled:opacity-40"
        >
          Undo ({undoStack.length})
        </button>
      </div>
      {error && <div className="rounded bg-red-50 px-3 py-1.5 text-xs text-red-700">{error}</div>}
      <div className="overflow-x-auto rounded border">
        <table className="w-full border-collapse text-sm" onPaste={handlePaste}>
          <thead className="bg-slate-50 text-left text-xs font-medium text-slate-600">
            <tr>
              {columns.map((col, cIdx) => (
                <th
                  key={col.key}
                  className="border-b border-r px-3 py-2"
                  onContextMenu={(e) => {
                    e.preventDefault();
                    moveColumn(cIdx, 1);
                  }}
                >
                  {col.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rIdx) => (
              <tr key={row.id} className="hover:bg-slate-50">
                {columns.map((col, cIdx) => {
                  const isEditing = activeCell?.row === rIdx && activeCell?.col === cIdx;
                  return (
                    <td
                      key={col.key}
                      className="border-b border-r px-3 py-1.5"
                      onClick={() => startEdit(rIdx, cIdx)}
                      onContextMenu={(e) => {
                        e.preventDefault();
                        startEdit(rIdx, cIdx);
                      }}
                    >
                      {isEditing ? (
                        <input
                          autoFocus
                          value={draft}
                          onChange={(e) => setDraft(e.target.value)}
                          onKeyDown={handleKeyDown}
                          onBlur={() => void commitCurrent()}
                          className="w-full rounded border border-blue-500 px-1.5 py-0.5 text-sm outline-none"
                        />
                      ) : (
                        <span>{String(row[col.key] ?? "—")}</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
