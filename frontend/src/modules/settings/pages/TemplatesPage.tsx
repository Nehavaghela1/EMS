import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { useCanEdit } from "../../../app/useCanEdit";
import {
  listTemplates,
  previewTemplate,
  resetTemplate,
  saveTemplate,
  type MessageTemplate,
} from "../../platform/api";

/**
 * Templates (phase 5, package 5.3; API Spec 10.2e). A list of templates; open one to
 * edit its subject and body, insert merge fields from the field picker, preview with
 * sample values, or put the shipped default back.
 */

export function TemplatesPage() {
  // Save (PUT), Use default wording (DELETE) and Preview (POST .../preview) all need
  // platform.templates configure company; reading the list and one template needs view.
  const { canConfigure } = useCanEdit("platform.templates", "company");
  const [params, setParams] = useSearchParams();
  const [templates, setTemplates] = useState<MessageTemplate[] | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [preview, setPreview] = useState<{ subject: string; text: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const bodyRef = useRef<HTMLTextAreaElement>(null);

  const selectedKey = params.get("key");
  const selected = templates?.find((t) => t.key === selectedKey) ?? null;

  useEffect(() => {
    listTemplates()
      .then(setTemplates)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  useEffect(() => {
    if (selected) {
      setSubject(selected.subject);
      setBody(selected.body);
      setPreview(null);
    }
    // Only when the selected template changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.key]);

  function replaceOne(updated: MessageTemplate) {
    setTemplates((list) => (list ?? []).map((t) => (t.key === updated.key ? updated : t)));
    setSubject(updated.subject);
    setBody(updated.body);
  }

  function insert(field: string) {
    const token = `{{ ${field} }}`;
    const el = bodyRef.current;
    if (!el) {
      setBody((b) => b + token);
      return;
    }
    const start = el.selectionStart ?? body.length;
    const end = el.selectionEnd ?? body.length;
    setBody(body.slice(0, start) + token + body.slice(end));
  }

  async function run(action: () => Promise<void>, done: string) {
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      await action();
      setStatus(done);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const dirty = selected !== null && (subject !== selected.subject || body !== selected.body);

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title={selected ? selected.label : "Templates"}
          action={
            selected ? (
              <div className="flex gap-2">
                <button
                  type="button"
                  data-esc-back
                  onClick={() => setParams({})}
                  className="px-4 py-2 border border-slate-300 text-sm rounded-md"
                >
                  Back to templates
                </button>
                {canConfigure && (
                  <button
                    type="button"
                    disabled={busy || !dirty || !subject.trim() || !body.trim()}
                    onClick={() =>
                      run(async () => replaceOne(await saveTemplate(selected.key, subject, body)), "Template saved.")
                    }
                    className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
                  >
                    Save
                  </button>
                )}
              </div>
            ) : undefined
          }
        />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-5xl">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {status && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            {status}
          </p>
        )}

        {!selected &&
          (templates === null ? (
            !error && <p className="text-slate-400">Loading templates…</p>
          ) : (
            <table className="w-full text-left text-sm border-t border-slate-200">
              <thead className="text-slate-500">
                <tr className="border-b border-slate-200">
                  <th className="py-2 pr-4 font-medium">Template</th>
                  <th className="py-2 pr-4 font-medium">Used for</th>
                  <th className="py-2 pr-4 font-medium">Wording</th>
                </tr>
              </thead>
              <tbody>
                {templates.map((t) => (
                  <tr key={t.key} className="border-b border-slate-200">
                    <td className="py-2 pr-4">
                      <button
                        type="button"
                        onClick={() => setParams({ key: t.key })}
                        className="text-indigo-700 hover:underline"
                      >
                        {t.label}
                      </button>
                    </td>
                    <td className="py-2 pr-4 text-slate-600">{t.description}</td>
                    <td className="py-2 pr-4 text-slate-600">{t.is_custom ? "Your own" : "Default"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))}

        {selected && (
          <div className="grid grid-cols-3 gap-8">
            <div className="col-span-2">
              <section aria-labelledby="tpl-wording" className="mb-6">
                <h2 id="tpl-wording" className="text-base font-semibold text-slate-900">
                  Wording
                </h2>
                <p className="text-sm text-slate-500 mb-3">{selected.description}</p>
                <label htmlFor="tpl-subject" className="block text-sm text-slate-800 mb-1">
                  Subject
                </label>
                {canConfigure ? (
                  <input
                    id="tpl-subject"
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    className="border border-slate-300 rounded px-2 py-1 text-sm w-full mb-3"
                  />
                ) : (
                  <p id="tpl-subject" className="text-sm text-slate-800 mb-3">
                    {subject}
                  </p>
                )}
                <label htmlFor="tpl-body" className="block text-sm text-slate-800 mb-1">
                  Body
                </label>
                {canConfigure ? (
                  <textarea
                    id="tpl-body"
                    ref={bodyRef}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    rows={12}
                    className="border border-slate-300 rounded px-2 py-1 text-sm w-full font-mono"
                  />
                ) : (
                  <pre
                    id="tpl-body"
                    className="text-sm text-slate-700 whitespace-pre-wrap border border-slate-200 rounded-md p-3 font-mono"
                  >
                    {body}
                  </pre>
                )}
                {canConfigure && (
                  <div className="flex gap-4 mt-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          const p = await previewTemplate(selected.key, subject, body);
                          setPreview({ subject: p.subject, text: p.text });
                        }, "Preview updated.")
                      }
                      className="text-sm text-indigo-700 hover:underline"
                    >
                      Preview
                    </button>
                    {selected.is_custom && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          run(async () => replaceOne(await resetTemplate(selected.key)), "Default wording restored.")
                        }
                        className="text-sm text-slate-600 hover:underline"
                      >
                        Use default wording
                      </button>
                    )}
                  </div>
                )}
              </section>
              {preview && (
                <section aria-labelledby="tpl-preview">
                  <h2 id="tpl-preview" className="text-base font-semibold text-slate-900">
                    Preview with sample values
                  </h2>
                  <p className="text-sm font-medium text-slate-800 mt-2">{preview.subject}</p>
                  <pre className="text-sm text-slate-700 whitespace-pre-wrap border border-slate-200 rounded-md p-3 mt-1">
                    {preview.text}
                  </pre>
                </section>
              )}
            </div>
            <aside aria-labelledby="tpl-fields">
              <h2 id="tpl-fields" className="text-base font-semibold text-slate-900">
                Fields
              </h2>
              {canConfigure && <p className="text-sm text-slate-500 mb-3">Click to insert into the body.</p>}
              <ul className="text-sm">
                {selected.fields.map((f) => (
                  <li key={f.name} className="py-1 border-b border-slate-200">
                    {canConfigure ? (
                      <button
                        type="button"
                        onClick={() => insert(f.name)}
                        className="text-indigo-700 hover:underline font-mono text-xs"
                      >
                        {`{{ ${f.name} }}`}
                      </button>
                    ) : (
                      <span className="font-mono text-xs">{`{{ ${f.name} }}`}</span>
                    )}
                    <div className="text-xs text-slate-500">{f.description}</div>
                  </li>
                ))}
              </ul>
            </aside>
          </div>
        )}
      </div>
    </div>
  );
}
