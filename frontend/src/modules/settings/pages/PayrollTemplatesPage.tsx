import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { EmptyState } from "../../../shared/components/EmptyState";
import { parseApiError } from "../../../shared/api/errors";
import { useCanEdit } from "../../../app/useCanEdit";
import {
  listDocumentTemplates,
  setDefaultDocumentTemplate,
  setDocumentEnabled,
  type DocumentKind,
  type DocumentLayout,
} from "../../payroll/api";
import { boxPath } from "../engine/boxes";
import { LetterEditor } from "../templates/LetterEditor";
import { PayslipCanvas } from "../templates/PayslipCanvas";
import { useTemplateDraft } from "../templates/useTemplateDraft";

/**
 * Settings → Payroll → Payslip and letter templates (package 19, S53–S58). A list of
 * the templates beside a live preview. A payslip is edited by clicking its blocks on the
 * preview; a letter beside its real PDF. Every payslip option is a catalogue setting:
 * the company-wide starting values and which template a location, department or
 * employment type gets are set on the settings engine's Payslip templates page.
 * A payslip already issued keeps the template it was issued with.
 */

const SETTINGS_PAGE = boxPath("payroll_documents", "payslip_templates");

type Selection = { kind: string; layout: string };

export function PayrollTemplatesPage() {
  const { canConfigure: canEdit } = useCanEdit("payroll.documents", "company");
  const [kinds, setKinds] = useState<DocumentKind[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [selected, setSelected] = useState<Selection | null>(null);
  const [pending, setPending] = useState<Selection | null>(null);
  const [dirty, setDirty] = useState(false);

  const reload = useCallback(async () => {
    setError(null);
    try {
      setKinds(await listDocumentTemplates());
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  function replaceKind(updated: DocumentKind) {
    setKinds((prev) => (prev ? prev.map((k) => (k.kind === updated.kind ? updated : k)) : prev));
  }

  function choose(next: Selection) {
    if (dirty) setPending(next);
    else setSelected(next);
  }

  async function act(action: () => Promise<DocumentKind>, message: string) {
    setError(null);
    setStatus(null);
    try {
      replaceKind(await action());
      setStatus(message);
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  const kind = kinds?.find((k) => k.kind === selected?.kind) ?? kinds?.[0] ?? null;
  const layout =
    kind?.layouts.find((l) => l.layout === selected?.layout) ??
    kind?.layouts.find((l) => l.is_default) ??
    kind?.layouts[0] ??
    null;

  return (
    <div className="flex h-full flex-col bg-white">
      <div className="flex-1 overflow-auto px-8 py-6">
        {error && (
          <div role="alert" className="mb-4 rounded-md border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}{" "}
            {!kinds && (
              <button type="button" onClick={() => void reload()} className="underline">
                Try again
              </button>
            )}
          </div>
        )}
        {status && (
          <p role="status" className="mb-4 rounded-md border border-slate-200 px-4 py-3 text-sm text-slate-700">
            {status}
          </p>
        )}
        {!kinds ? (
          !error && <p className="text-slate-400">Loading templates…</p>
        ) : !kind || !layout ? (
          <EmptyState message="There are no templates to show." />
        ) : (
          <div className="flex flex-col gap-6 lg:flex-row">
            <aside aria-label="Templates" className="shrink-0 self-start lg:w-72">
              <label htmlFor="template-kind" className="block text-xs font-semibold uppercase tracking-wide text-slate-500">
                Document
              </label>
              <select
                id="template-kind"
                value={kind.kind}
                onChange={(e) => choose({ kind: e.target.value, layout: "" })}
                className="mt-1 mb-3 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              >
                {(["payslip", "letter"] as const).map((group) => (
                  <optgroup key={group} label={group === "payslip" ? "Payslips" : "Letters"}>
                    {kinds
                      .filter((k) => k.group === group)
                      .map((k) => (
                        <option key={k.kind} value={k.kind}>
                          {k.label}
                          {k.enabled === false ? " (off)" : ""}
                        </option>
                      ))}
                  </optgroup>
                ))}
              </select>
              <ul aria-label={`${kind.label} templates`} className="m-0 list-none space-y-1 p-0">
                {kind.layouts.map((l) => (
                  <li key={l.layout}>
                    <button
                      type="button"
                      onClick={() => choose({ kind: kind.kind, layout: l.layout })}
                      aria-current={l.layout === layout.layout ? "true" : undefined}
                      className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                        l.layout === layout.layout
                          ? "bg-indigo-50 font-semibold text-indigo-800 ring-1 ring-indigo-200"
                          : "text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span>{l.name ?? l.label}</span>
                        {l.is_default && (
                          <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-semibold text-white">Default</span>
                        )}
                      </span>
                      <span className="block text-xs font-normal text-slate-500">
                        {l.label} layout · version {l.version ?? 1}
                        {l.is_custom ? " · customised" : ""}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {kind.group === "payslip" ? (
                <p className="mt-4 text-xs text-slate-500">
                  Starting values for every payslip template, and which template a location, department or
                  employment type gets, are on{" "}
                  <Link to={SETTINGS_PAGE} className="text-indigo-700 underline">
                    Payslip template settings
                  </Link>
                  . A payslip already issued keeps the template it was issued with.
                </p>
              ) : (
                <LetterSwitch kind={kind} canEdit={canEdit} act={act} />
              )}
            </aside>
            <Workspace
              key={`${kind.kind}:${layout.layout}`}
              kind={kind}
              layout={layout}
              canEdit={canEdit}
              onDirty={setDirty}
              onSaved={(updated, message) => {
                replaceKind(updated);
                setStatus(message);
              }}
              onDefault={() =>
                act(
                  () => setDefaultDocumentTemplate(kind.kind, layout.layout),
                  `${layout.name ?? layout.label} is now the default ${kind.label.toLowerCase()}.`,
                )
              }
            />
          </div>
        )}
      </div>
      <ConfirmDialog
        open={pending !== null}
        title="Leave without saving?"
        message="Your changes to this template have not been saved."
        confirmLabel="Leave without saving"
        danger
        onConfirm={() => {
          setSelected(pending);
          setPending(null);
          setDirty(false);
        }}
        onCancel={() => setPending(null)}
      />
    </div>
  );
}

function LetterSwitch({
  kind,
  canEdit,
  act,
}: {
  kind: DocumentKind;
  canEdit: boolean;
  act: (action: () => Promise<DocumentKind>, message: string) => Promise<void>;
}) {
  const turn = (on: boolean) =>
    act(() => setDocumentEnabled(kind.kind, on), `${kind.label} is switched ${on ? "on" : "off"}.`);
  return (
    <div role="note" className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
      <p className="font-semibold text-slate-800">
        {kind.enabled === false ? `${kind.label} is switched off` : `${kind.label} is switched on`}
      </p>
      <p className="mt-1">
        {kind.enabled === false
          ? "While it is off, HR cannot issue it and employees cannot download it."
          : "Who may download it themselves is set in "}
        {kind.enabled !== false && (
          <Link to="/settings/payroll-portal" className="text-indigo-700 underline">
            Employee payroll portal
          </Link>
        )}
      </p>
      {kind.employee_download !== null && (
        <p className="mt-1">{kind.employee_download ? "Employees can download it." : "HR only."}</p>
      )}
      {canEdit && (
        <button
          type="button"
          onClick={() => void turn(kind.enabled === false)}
          className={
            kind.enabled === false
              ? "mt-2 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white"
              : "mt-2 text-slate-500 underline"
          }
        >
          {kind.enabled === false ? "Enable now" : "Switch off"}
        </button>
      )}
    </div>
  );
}

interface WorkspaceProps {
  kind: DocumentKind;
  layout: DocumentLayout;
  canEdit: boolean;
  onDirty: (dirty: boolean) => void;
  onSaved: (updated: DocumentKind, message: string) => void;
  onDefault: () => void;
}

function Workspace({ kind, layout, canEdit, onDirty, onSaved, onDefault }: WorkspaceProps) {
  const edit = useTemplateDraft(kind, layout, onSaved);
  const [confirmReset, setConfirmReset] = useState(false);
  const { dirty } = edit;

  useEffect(() => onDirty(dirty), [dirty, onDirty]);

  const button = "rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50";
  return (
    <section aria-label="Template" className="min-w-0 flex-1">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3 border-b border-slate-200 pb-3">
        <div>
          {canEdit ? (
            <>
              <label htmlFor="template-name" className="block text-xs text-slate-500">
                Template name
              </label>
              <input
                id="template-name"
                value={String(edit.draft.name ?? "")}
                maxLength={80}
                onChange={(e) => edit.set("name", e.target.value)}
                className="mt-0.5 rounded-md border border-slate-300 px-2 py-1 text-base font-semibold"
              />
            </>
          ) : (
            <h2 className="text-base font-semibold text-slate-900">{layout.name ?? layout.label}</h2>
          )}
          <p className="mt-1 text-xs text-slate-500">
            {kind.label} · {layout.description} · version {layout.version ?? 1}
            {dirty ? " · unsaved changes, shown in the preview" : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canEdit && !layout.is_default && (
            <button type="button" onClick={onDefault} className={button}>
              Set as default
            </button>
          )}
          {canEdit && (layout.is_custom || dirty) && (
            <button type="button" onClick={() => setConfirmReset(true)} className={button}>
              Reset to starting values
            </button>
          )}
          <button type="button" onClick={() => void edit.downloadPdf()} className={button}>
            Download PDF preview
          </button>
          {canEdit && dirty && (
            <>
              <button type="button" onClick={edit.discard} className={button}>
                Discard changes
              </button>
              <button
                type="button"
                onClick={() => void edit.save()}
                aria-busy={edit.busy}
                className="rounded-md bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-700"
              >
                {edit.busy ? "Saving…" : "Save"}
              </button>
            </>
          )}
        </div>
      </div>
      {edit.error && (
        <p role="alert" className="mb-3 rounded-md border border-red-200 px-4 py-2 text-sm text-red-700">
          {edit.error}
        </p>
      )}
      {kind.group === "payslip" ? (
        <PayslipCanvas kind={kind} layout={layout} edit={edit} canEdit={canEdit} />
      ) : (
        <LetterEditor kind={kind} layout={layout} edit={edit} canEdit={canEdit} />
      )}
      <ConfirmDialog
        open={confirmReset}
        title="Reset to the starting values?"
        message={`Every change to ${layout.name ?? layout.label} goes back to the company's starting values. Whether it is the default stays as it is. Payslips already issued do not change.`}
        confirmLabel="Reset"
        danger
        busy={edit.busy}
        onConfirm={() => {
          setConfirmReset(false);
          void edit.reset();
        }}
        onCancel={() => setConfirmReset(false)}
      />
    </section>
  );
}
