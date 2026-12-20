import { useRef } from "react";
import { Drawer } from "../../../shared/ui";
import {
  ImportWizard,
  type ImportCommitResult,
  type ImportPreviewRow,
  type ImportValidationResult,
} from "../../../shared/components/ImportWizard";
import { parseApiError } from "../../../shared/api/errors";
import { applySettingsImport, exportSettings, previewSettingsImport, type ImportRow } from "./api";

const COLUMNS = [
  { key: "key", label: "key", required: true },
  { key: "value", label: "value", required: true },
];

const INSTRUCTIONS = [
  "Download this company's settings as a file (Export), or use a file exported from another company you manage.",
  "Upload it. A settings file (.json) is read whole; a spreadsheet saved as CSV needs a key column and a value column.",
  "The preview lists every value that would change. Statutory, country-specific and company-only values are never imported.",
  "Apply writes only the listed changes, in one step, and records it in the audit log.",
];

export function downloadJson(name: string, body: unknown) {
  const blob = new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function downloadSettingsExport() {
  const file = await exportSettings();
  downloadJson(`settings-${file.exported_at.slice(0, 10)}.json`, file);
}

function readText(file: File): Promise<string> {
  if (typeof file.text === "function") return file.text();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsText(file);
  });
}

function parseCell(raw: string): unknown {
  const text = raw.trim();
  if (text === "") return "";
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** A settings file: the export's JSON, or a CSV with the mapped key and value columns. */
export async function readSettingsFile(file: File, mapping: Record<string, string>): Promise<Record<string, unknown>> {
  const text = await readText(file);
  if (file.name.toLowerCase().endsWith(".json") || text.trimStart().startsWith("{")) {
    let body: unknown;
    try {
      body = JSON.parse(text);
    } catch {
      throw new Error("This is not a settings file: it is not valid JSON.");
    }
    const settings = (body as { settings?: unknown })?.settings;
    if (!settings || typeof settings !== "object" || Array.isArray(settings)) {
      throw new Error("This is not a settings file: it has no settings in it.");
    }
    return settings as Record<string, unknown>;
  }
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== "");
  if (lines.length < 2) throw new Error("The file has no rows to import.");
  const header = lines[0].split(",").map((h) => h.trim());
  const keyAt = header.indexOf(mapping.key ?? "key");
  const valueAt = header.indexOf(mapping.value ?? "value");
  if (keyAt < 0 || valueAt < 0) throw new Error("Match the key and value columns first.");
  const out: Record<string, unknown> = {};
  for (const line of lines.slice(1)) {
    const cells = line.split(",");
    const key = (cells[keyAt] ?? "").trim();
    if (key) out[key] = parseCell(cells.slice(valueAt).join(","));
  }
  return out;
}

const show = (v: unknown) => (v === null || v === undefined ? "—" : typeof v === "string" ? v || "(empty)" : JSON.stringify(v));

function toPreviewRow(row: ImportRow, index: number): ImportPreviewRow {
  return {
    rowNumber: index + 1,
    data: { key: row.label, value: `${show(row.current)} → ${show(row.incoming)}` },
    action: row.action === "change" ? "overwrite" : "error",
    errors: row.action === "change" ? undefined : [row.reason ?? (row.action === "unchanged" ? "Already this value." : "Not imported.")],
  };
}

export interface ImportSettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}

/** S17: preview-then-apply, through the one shared ImportWizard. */
export function ImportSettingsDrawer({ open, onClose, onImported }: ImportSettingsDrawerProps) {
  const parsed = useRef<Record<string, unknown>>({});

  async function validate(file: File, mapping: Record<string, string>): Promise<ImportValidationResult> {
    try {
      parsed.current = await readSettingsFile(file, mapping);
      const preview = await previewSettingsImport(parsed.current);
      const shown = preview.rows.filter((r) => r.action !== "unchanged");
      return {
        rows: shown.map(toPreviewRow),
        validCount: preview.change_count,
        errorCount: preview.excluded_count + preview.error_count,
      };
    } catch (e) {
      throw new Error(e instanceof Error && !("isAxiosError" in e) ? e.message : parseApiError(e).message);
    }
  }

  async function commit(): Promise<ImportCommitResult> {
    try {
      const result = await applySettingsImport(parsed.current);
      onImported();
      return { importedCount: result.applied, failedCount: 0 };
    } catch (e) {
      throw new Error(parseApiError(e).message);
    }
  }

  return (
    <Drawer open={open} onClose={onClose} title="Import settings" description="Nothing is written until you apply the preview.">
      <ImportWizard
        title="Import settings"
        columns={COLUMNS}
        instructions={INSTRUCTIONS}
        onDownloadTemplate={downloadSettingsExport}
        onValidate={validate}
        onCommit={commit}
        onCancel={onClose}
      />
    </Drawer>
  );
}
