import { useEffect, useMemo, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import {
  createPerformanceQuestion,
  getCycleConfig,
  listPerformanceCycles,
  listPerformanceQuestions,
  reorderPerformanceQuestions,
  updateCycleConfig,
  updatePerformanceQuestion,
  type AnswerType,
  type AppliesTo,
  type CycleConfig,
  type CycleType,
  type PerformanceCycle,
  type PerformanceQuestion,
  type RatingScale,
  type Reviewers,
} from "../../performance/api";

/**
 * Settings, Performance (work prompt 26): a cycle's basics, its rating scale drawn with
 * its labels editable in place, and the company's question bank as a pre-ticked list.
 *
 * The weightage total updates as the owner types and is flagged while it is not 100; the
 * server refuses to open a cycle whose weightages do not total 100 whatever this shows.
 * A cycle's settings change only while it is a draft. Editing a question a past cycle
 * asked makes a new version on the server; past reviews keep the wording they answered.
 */

const FREQUENCIES: { value: CycleType; label: string }[] = [
  { value: "annual", label: "Annual" },
  { value: "half_yearly", label: "Half-yearly" },
  { value: "quarterly", label: "Quarterly" },
];
const SCALES: { value: RatingScale; label: string }[] = [
  { value: "one_to_five", label: "1 to 5" },
  { value: "one_to_ten", label: "1 to 10" },
  { value: "labels", label: "Labels only" },
];
const REVIEWERS: { value: Reviewers; label: string }[] = [
  { value: "both", label: "Self and manager" },
  { value: "manager", label: "Manager only" },
  { value: "self", label: "Self only" },
];
const ANSWER_TYPES: { value: AnswerType; label: string }[] = [
  { value: "rating", label: "Rating" },
  { value: "yes_no", label: "Yes / no" },
  { value: "text", label: "Free text" },
];
const AUDIENCES: { value: AppliesTo; label: string }[] = [
  { value: "both", label: "Self and manager" },
  { value: "self", label: "Self review" },
  { value: "manager", label: "Manager review" },
];
const POINTS: Record<RatingScale, number | null> = { one_to_five: 5, one_to_ten: 10, labels: null };
const DEFAULT_LABELS: Record<RatingScale, string[]> = {
  one_to_five: ["Needs improvement", "Below expectations", "Meets expectations", "Exceeds expectations", "Outstanding"],
  one_to_ten: Array.from({ length: 10 }, (_, i) => String(i + 1)),
  labels: ["Needs improvement", "Meets expectations", "Exceeds expectations"],
};

interface Section {
  name: string;
  weight: string;
}

interface Draft {
  cycle_type: CycleType;
  rating_scale: RatingScale;
  rating_labels: string[];
  self_review_enabled: boolean;
  reviewers: Reviewers;
  min_service_months: string;
  sections: Section[];
  question_ids: string[];
}

function toDraft(c: CycleConfig): Draft {
  return {
    cycle_type: c.cycle_type,
    rating_scale: c.rating_scale,
    rating_labels: [...c.rating_labels],
    self_review_enabled: c.self_review_enabled,
    reviewers: c.reviewers,
    min_service_months: String(c.min_service_months),
    sections: Object.entries(c.section_weightages).map(([name, weight]) => ({ name, weight: String(weight) })),
    question_ids: c.questions.map((q) => q.id),
  };
}

const weightOf = (s: Section): number => {
  const n = Number(s.weight);
  return Number.isFinite(n) ? n : 0;
};

export function PerformanceSettingsPage() {
  const canEdit = useCan("performance.cycles", "configure", "company");
  // 9A F: the question bank is template work, granted apart from cycle settings.
  const canEditBank = useCan("performance.templates", "configure", "company");
  const [cycles, setCycles] = useState<PerformanceCycle[] | null>(null);
  const [cycleId, setCycleId] = useState<string>("");
  const [config, setConfig] = useState<CycleConfig | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [bank, setBank] = useState<PerformanceQuestion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [mine, setMine] = useState({ text: "", competency: "", answer_type: "rating" as AnswerType, applies_to: "both" as AppliesTo });

  useEffect(() => {
    Promise.all([listPerformanceCycles(undefined, 1, 100), listPerformanceQuestions()])
      .then(([page, questions]) => {
        setCycles(page.items);
        setBank(questions);
        const first = page.items.find((c) => c.status === "draft") ?? page.items[0];
        if (first) setCycleId(first.id);
      })
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  useEffect(() => {
    if (!cycleId) return;
    setSaved(false);
    getCycleConfig(cycleId)
      .then((c) => {
        setConfig(c);
        setDraft(toDraft(c));
      })
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, [cycleId]);

  const total = useMemo(() => (draft ? draft.sections.reduce((sum, s) => sum + weightOf(s), 0) : 0), [draft]);
  const editable = canEdit && config?.status === "draft";

  function change(patch: Partial<Draft>) {
    setSaved(false);
    setDraft((d) => (d ? { ...d, ...patch } : d));
  }

  function setScale(scale: RatingScale) {
    if (!draft) return;
    change({ rating_scale: scale, rating_labels: [...DEFAULT_LABELS[scale]] });
  }

  async function save() {
    if (!draft) return;
    setError(null);
    try {
      const next = await updateCycleConfig(cycleId, {
        cycle_type: draft.cycle_type,
        rating_scale: draft.rating_scale,
        rating_labels: draft.rating_labels,
        self_review_enabled: draft.self_review_enabled,
        reviewers: draft.reviewers,
        min_service_months: Number(draft.min_service_months) || 0,
        section_weightages: Object.fromEntries(draft.sections.map((s) => [s.name.trim(), weightOf(s)])),
        question_ids: draft.question_ids,
      });
      setConfig(next);
      setDraft(toDraft(next));
      setSaved(true);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function bankAct(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      setBank(await listPerformanceQuestions());
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  function move(from: number, to: number) {
    if (!bank || to < 0 || to >= bank.length) return;
    const ids = bank.map((q) => q.id);
    const [id] = ids.splice(from, 1);
    ids.splice(to, 0, id);
    void bankAct(() => reorderPerformanceQuestions(ids));
  }

  function saveText() {
    if (!editing) return;
    const text = editing.text.trim();
    const row = bank?.find((q) => q.id === editing.id);
    setEditing(null);
    if (!text || !row || text === row.text) return;
    void bankAct(() => updatePerformanceQuestion(row.id, { text }));
  }

  // The cycle's question list: the ticked bank questions, plus any the cycle already asks.
  const choosable = (bank ?? []).filter((q) => q.is_active || draft?.question_ids.includes(q.id));
  const askedOld = (config?.questions ?? []).filter((q) => !(bank ?? []).some((b) => b.id === q.id));

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-4xl space-y-10">
        {error && (
          <p role="alert" className="text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}

        <section aria-labelledby="cycle-basics">
          <h2 id="cycle-basics" className="text-lg font-semibold text-slate-900 mb-3">
            Cycle basics
          </h2>
          {cycles === null ? (
            !error && <p className="text-slate-400">Loading…</p>
          ) : cycles.length === 0 ? (
            <p className="text-sm text-slate-500">No cycles yet. Create one on the Performance cycles screen first.</p>
          ) : (
            <>
              <label className="block text-sm text-slate-700 mb-4">
                Cycle
                <select
                  value={cycleId}
                  onChange={(e) => setCycleId(e.target.value)}
                  className="ml-3 border border-slate-300 rounded-md px-2 py-1"
                >
                  {cycles.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.status})
                    </option>
                  ))}
                </select>
              </label>
              {config && config.status !== "draft" && (
                <p className="mb-4 text-sm text-slate-500">This cycle has opened, so its settings are fixed.</p>
              )}
              {draft && (
                <div className="grid grid-cols-2 gap-4 text-sm">
                  <label className="flex flex-col gap-1">
                    Frequency
                    <select
                      value={draft.cycle_type}
                      disabled={!editable}
                      onChange={(e) => change({ cycle_type: e.target.value as CycleType })}
                      className="border border-slate-300 rounded-md px-2 py-1"
                    >
                      {FREQUENCIES.map((f) => (
                        <option key={f.value} value={f.value}>
                          {f.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-1">
                    Who reviews
                    <select
                      value={draft.reviewers}
                      disabled={!editable}
                      onChange={(e) => change({ reviewers: e.target.value as Reviewers })}
                      className="border border-slate-300 rounded-md px-2 py-1"
                    >
                      {REVIEWERS.map((r) => (
                        <option key={r.value} value={r.value} disabled={r.value === "self" && !draft.self_review_enabled}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={draft.self_review_enabled}
                      disabled={!editable}
                      onChange={(e) =>
                        change({
                          self_review_enabled: e.target.checked,
                          ...(!e.target.checked && draft.reviewers === "self" ? { reviewers: "manager" as Reviewers } : {}),
                        })
                      }
                    />
                    Self review on
                  </label>
                  <label className="flex flex-col gap-1">
                    Minimum months of service to be included
                    <input
                      type="number"
                      min={0}
                      max={120}
                      value={draft.min_service_months}
                      disabled={!editable}
                      onChange={(e) => change({ min_service_months: e.target.value })}
                      className="border border-slate-300 rounded-md px-2 py-1 w-32"
                    />
                  </label>
                </div>
              )}

              {draft && (
                <fieldset className="mt-6">
                  <legend className="text-sm font-medium text-slate-800 mb-2">Section weightages</legend>
                  <ul className="space-y-2">
                    {draft.sections.map((s, i) => (
                      <li key={i} className="flex items-center gap-2 text-sm">
                        <input
                          aria-label={`Section ${i + 1} name`}
                          value={s.name}
                          disabled={!editable}
                          maxLength={50}
                          onChange={(e) =>
                            change({ sections: draft.sections.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })
                          }
                          className="border border-slate-300 rounded-md px-2 py-1"
                        />
                        <input
                          aria-label={`${s.name || `Section ${i + 1}`} weightage`}
                          type="number"
                          min={0}
                          max={100}
                          value={s.weight}
                          disabled={!editable}
                          onChange={(e) =>
                            change({ sections: draft.sections.map((x, j) => (j === i ? { ...x, weight: e.target.value } : x)) })
                          }
                          className="border border-slate-300 rounded-md px-2 py-1 w-20"
                        />
                        <span className="text-slate-400">%</span>
                        {editable && draft.sections.length > 1 && (
                          <button
                            type="button"
                            aria-label={`Remove ${s.name || `section ${i + 1}`}`}
                            onClick={() => change({ sections: draft.sections.filter((_, j) => j !== i) })}
                            className="text-slate-500 hover:underline"
                          >
                            Remove
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                  {editable && draft.sections.length < 10 && (
                    <button
                      type="button"
                      onClick={() => change({ sections: [...draft.sections, { name: "", weight: "0" }] })}
                      className="mt-2 text-sm text-indigo-600 hover:underline"
                    >
                      + Add section
                    </button>
                  )}
                  <p role="status" className={`mt-2 text-sm ${total === 100 ? "text-slate-600" : "text-red-700"}`}>
                    Total {total}%{total === 100 ? "" : ` — must total 100 before the cycle can open`}
                  </p>
                </fieldset>
              )}

              {draft && (
                <fieldset className="mt-6">
                  <legend className="text-sm font-medium text-slate-800 mb-2">Questions in this cycle</legend>
                  <ul className="space-y-1 text-sm">
                    {[...askedOld, ...choosable].map((q) => (
                      <li key={q.id}>
                        <label className="flex items-center gap-2">
                          <input
                            type="checkbox"
                            aria-label={`Ask: ${q.text}`}
                            checked={draft.question_ids.includes(q.id)}
                            disabled={!editable}
                            onChange={(e) =>
                              change({
                                question_ids: e.target.checked
                                  ? [...draft.question_ids, q.id]
                                  : draft.question_ids.filter((id) => id !== q.id),
                              })
                            }
                          />
                          <span>{q.text}</span>
                          <span className="text-slate-400">{q.competency}</span>
                        </label>
                      </li>
                    ))}
                  </ul>
                </fieldset>
              )}
            </>
          )}
        </section>

        {draft && (
          <section aria-labelledby="rating-scale">
            <h2 id="rating-scale" className="text-lg font-semibold text-slate-900 mb-3">
              Rating scale
            </h2>
            <label className="block text-sm text-slate-700 mb-4">
              Scale
              <select
                value={draft.rating_scale}
                disabled={!editable}
                onChange={(e) => setScale(e.target.value as RatingScale)}
                className="ml-3 border border-slate-300 rounded-md px-2 py-1"
              >
                {SCALES.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
            <ol aria-label="Rating points" className="flex flex-wrap items-start gap-3">
              {draft.rating_labels.map((label, i) => (
                <li key={i} className="flex flex-col items-center gap-1 w-28">
                  <span className="w-9 h-9 rounded-full border-2 border-indigo-500 text-indigo-700 flex items-center justify-center font-semibold">
                    {i + 1}
                  </span>
                  <input
                    aria-label={`Label for point ${i + 1}`}
                    value={label}
                    maxLength={50}
                    disabled={!editable}
                    onChange={(e) =>
                      change({ rating_labels: draft.rating_labels.map((x, j) => (j === i ? e.target.value : x)) })
                    }
                    className="w-full text-center text-xs border border-slate-200 rounded px-1 py-1"
                  />
                </li>
              ))}
            </ol>
            {editable && POINTS[draft.rating_scale] === null && (
              <div className="mt-2 flex gap-3 text-sm">
                {draft.rating_labels.length < 10 && (
                  <button
                    type="button"
                    onClick={() => change({ rating_labels: [...draft.rating_labels, ""] })}
                    className="text-indigo-600 hover:underline"
                  >
                    + Add point
                  </button>
                )}
                {draft.rating_labels.length > 2 && (
                  <button
                    type="button"
                    onClick={() => change({ rating_labels: draft.rating_labels.slice(0, -1) })}
                    className="text-slate-500 hover:underline"
                  >
                    Remove last point
                  </button>
                )}
              </div>
            )}
          </section>
        )}

        {editable && draft && (
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => void save()}
              className="px-4 py-2 bg-indigo-600 text-white text-sm rounded-md"
            >
              Save cycle settings
            </button>
            {saved && <span className="text-sm text-slate-500">Saved.</span>}
          </div>
        )}

        <section aria-labelledby="question-bank">
          <h2 id="question-bank" className="text-lg font-semibold text-slate-900 mb-1">
            Question bank
          </h2>
          <p className="mb-3 text-sm text-slate-500">
            Ticked questions go into every new cycle. Click a question to change its wording; a cycle that has already
            opened keeps the wording it asked.
          </p>
          {bank === null ? (
            !error && <p className="text-slate-400">Loading…</p>
          ) : (
            <ul aria-label="Question bank" className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
              {bank.map((q, i) => (
                <li key={q.id} className="px-4 py-2.5 flex items-center gap-3 text-sm hover:bg-slate-50/70 transition-colors">
                  <input
                    type="checkbox"
                    aria-label={`Use ${q.text}`}
                    checked={q.is_active}
                    disabled={!canEditBank}
                    onChange={(e) => bankAct(() => updatePerformanceQuestion(q.id, { is_active: e.target.checked }))}
                  />
                  {editing?.id === q.id ? (
                    <input
                      aria-label={`Wording of ${q.text}`}
                      autoFocus
                      value={editing.text}
                      maxLength={500}
                      onChange={(e) => setEditing({ id: q.id, text: e.target.value })}
                      onBlur={saveText}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") saveText();
                        if (e.key === "Escape") setEditing(null);
                      }}
                      className="flex-1 border border-slate-300 rounded-md px-2 py-1"
                    />
                  ) : canEditBank ? (
                    <button
                      type="button"
                      title="Click to change the wording"
                      onClick={() => setEditing({ id: q.id, text: q.text })}
                      className={`flex-1 text-left ${q.is_active ? "text-slate-900" : "text-slate-400"}`}
                    >
                      {q.text}
                    </button>
                  ) : (
                    <span className="flex-1">{q.text}</span>
                  )}
                  <span className="text-slate-500">{q.competency}</span>
                  <span className="text-slate-400">{ANSWER_TYPES.find((a) => a.value === q.answer_type)?.label}</span>
                  {canEditBank && (
                    <>
                      <button type="button" aria-label={`Move ${q.text} up`} disabled={i === 0} onClick={() => move(i, i - 1)} className="text-slate-500 disabled:opacity-30">
                        ↑
                      </button>
                      <button type="button" aria-label={`Move ${q.text} down`} disabled={i === bank.length - 1} onClick={() => move(i, i + 1)} className="text-slate-500 disabled:opacity-30">
                        ↓
                      </button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
          {canEditBank && bank !== null && (
            <form
              className="mt-4 flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!mine.text.trim() || !mine.competency.trim()) return;
                void bankAct(async () => {
                  await createPerformanceQuestion({
                    text: mine.text.trim(),
                    competency: mine.competency.trim(),
                    answer_type: mine.answer_type,
                    applies_to: mine.applies_to,
                  });
                  setMine({ text: "", competency: "", answer_type: "rating", applies_to: "both" });
                });
              }}
            >
              <input
                aria-label="Your question"
                value={mine.text}
                maxLength={500}
                onChange={(e) => setMine((m) => ({ ...m, text: e.target.value }))}
                placeholder="Write your own question"
                className="flex-1 min-w-64 border border-slate-300 rounded-md px-3 py-2 text-sm"
              />
              <input
                aria-label="Competency"
                list="performance-competencies"
                value={mine.competency}
                maxLength={100}
                onChange={(e) => setMine((m) => ({ ...m, competency: e.target.value }))}
                placeholder="Competency"
                className="w-40 border border-slate-300 rounded-md px-3 py-2 text-sm"
              />
              <datalist id="performance-competencies">
                {[...new Set(bank.map((q) => q.competency))].map((c) => (
                  <option key={c} value={c} />
                ))}
              </datalist>
              <select
                aria-label="Answer type"
                value={mine.answer_type}
                onChange={(e) => setMine((m) => ({ ...m, answer_type: e.target.value as AnswerType }))}
                className="border border-slate-300 rounded-md px-2 py-2 text-sm"
              >
                {ANSWER_TYPES.map((a) => (
                  <option key={a.value} value={a.value}>
                    {a.label}
                  </option>
                ))}
              </select>
              <select
                aria-label="Asked in"
                value={mine.applies_to}
                onChange={(e) => setMine((m) => ({ ...m, applies_to: e.target.value as AppliesTo }))}
                className="border border-slate-300 rounded-md px-2 py-2 text-sm"
              >
                {AUDIENCES.map((a) => (
                  <option key={a.value} value={a.value}>
                    {a.label}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={!mine.text.trim() || !mine.competency.trim()}
                className="px-3 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50"
              >
                + Write my own
              </button>
            </form>
          )}
        </section>
      </div>
    </div>
  );
}
