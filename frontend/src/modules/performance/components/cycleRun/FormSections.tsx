import type { EntryIn, FormSection } from "../../api/cycleRun";

const FIELD = "w-full rounded-control border border-border bg-surface px-3 py-2 text-body";

export type EntryMap = Record<string, EntryIn>;

export const entryKey = (method: string, itemKey: string) => `${method}:${itemKey}`;

/** The entries a form already holds, keyed by section and item. */
export function entriesFrom(sections: FormSection[]): EntryMap {
  const out: EntryMap = {};
  for (const s of sections) {
    for (const i of s.items) {
      out[entryKey(s.method, i.item_key)] = {
        method: s.method,
        item_key: i.item_key,
        rating: i.rating,
        is_na: i.is_na,
        comment: i.comment,
      };
    }
  }
  return out;
}

/** Only the items someone has touched go to the server. */
export function entriesToSend(entries: EntryMap): EntryIn[] {
  return Object.values(entries).filter((e) => e.rating !== null || e.is_na || (e.comment ?? "").trim() !== "");
}

interface EditableProps {
  sections: FormSection[];
  entries: EntryMap;
  onChange: (next: EntryMap) => void;
  ratingMax: string;
  ratingStep: string;
  minCommentLength: number;
  disabled: boolean;
}

/** The sections of a form being written: one block per enabled module, in the configured
 * order, each item with its rating (unless the module is comment only), N/A where the
 * cycle allows it, and a comment. */
export function EditableSections({
  sections,
  entries,
  onChange,
  ratingMax,
  ratingStep,
  minCommentLength,
  disabled,
}: EditableProps) {
  const set = (method: string, itemKey: string, patch: Partial<EntryIn>) => {
    const k = entryKey(method, itemKey);
    const current = entries[k] ?? { method, item_key: itemKey, rating: null, is_na: false, comment: null };
    onChange({ ...entries, [k]: { ...current, ...patch } });
  };
  if (sections.length === 0) {
    return <p className="text-body text-text-secondary m-0">Nothing to rate in this form.</p>;
  }
  return (
    <div className="flex flex-col gap-6">
      {sections.map((s) => (
        <section key={s.method} aria-label={s.title} className="flex flex-col gap-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-section font-semibold text-text-primary m-0">{s.title}</h3>
            <span className="text-caption text-text-secondary">
              {s.has_ratings ? (s.ratings_mandatory ? "Rating required" : "Rating optional") : "Comments only"}
              {s.has_comments && s.comments_mandatory ? " · comment required" : ""}
            </span>
          </div>
          {s.items.length === 0 ? (
            <p className="text-body text-text-secondary m-0">No {s.title.toLowerCase()} assigned for this cycle.</p>
          ) : (
            <ul className="flex flex-col gap-3 m-0 p-0 list-none">
              {s.items.map((item) => {
                const e = entries[entryKey(s.method, item.item_key)];
                const id = `${s.method}-${item.item_key}`;
                const comment = e?.comment ?? "";
                const short = minCommentLength > 0 && comment.trim() !== "" && comment.trim().length < minCommentLength;
                return (
                  <li key={item.item_key} className="rounded-card border border-border p-4 flex flex-col gap-3">
                    <span className="text-body font-medium text-text-primary">{item.label}</span>
                    {s.has_ratings && (
                      <div className="flex flex-wrap items-center gap-4">
                        <label htmlFor={`${id}-rating`} className="text-caption text-text-secondary">
                          Rating (0 to {ratingMax})
                        </label>
                        <input
                          id={`${id}-rating`}
                          type="number"
                          min={0}
                          max={Number(ratingMax)}
                          step={Number(ratingStep)}
                          disabled={disabled || e?.is_na}
                          value={e?.rating ?? ""}
                          onChange={(ev) => set(s.method, item.item_key, { rating: ev.target.value === "" ? null : ev.target.value })}
                          className="w-24 rounded-control border border-border bg-surface px-3 py-2 text-body"
                        />
                        {s.allow_na && (
                          <label className="flex items-center gap-2 text-body text-text-primary">
                            <input
                              type="checkbox"
                              disabled={disabled}
                              checked={e?.is_na ?? false}
                              onChange={(ev) =>
                                set(s.method, item.item_key, { is_na: ev.target.checked, rating: ev.target.checked ? null : e?.rating ?? null })
                              }
                            />
                            Not applicable
                          </label>
                        )}
                      </div>
                    )}
                    {s.has_comments && (
                      <div className="flex flex-col gap-1">
                        <label htmlFor={`${id}-comment`} className="text-caption text-text-secondary">
                          Comment
                        </label>
                        <textarea
                          id={`${id}-comment`}
                          rows={2}
                          maxLength={5000}
                          disabled={disabled}
                          value={comment}
                          onChange={(ev) => set(s.method, item.item_key, { comment: ev.target.value })}
                          className={FIELD}
                        />
                        {short && (
                          <span className="text-caption text-danger">At least {minCommentLength} characters.</span>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}

/** Someone else's form, read only. */
export function ReadOnlySections({ sections }: { sections: FormSection[] }) {
  return (
    <div className="flex flex-col gap-4">
      {sections.map((s) => (
        <section key={s.method} aria-label={s.title} className="flex flex-col gap-2">
          <h4 className="text-body font-semibold text-text-primary m-0">{s.title}</h4>
          <ul className="flex flex-col gap-2 m-0 p-0 list-none">
            {s.items.map((i) => (
              <li key={i.item_key} className="text-body text-text-primary">
                <span className="font-medium">{i.label}</span>
                {s.has_ratings && (
                  <span className="text-text-secondary"> · {i.is_na ? "N/A" : i.rating ?? "not rated"}</span>
                )}
                {i.comment ? <p className="m-0 text-text-secondary">{i.comment}</p> : null}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
