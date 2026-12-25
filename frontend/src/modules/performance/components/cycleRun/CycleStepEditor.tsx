import { useEffect, useState } from "react";
import { Button, Select, Toggle } from "../../../../shared/ui";
import { parseApiError } from "../../../../shared/api/errors";
import { listDepartments, listPeopleList } from "../../../hr/api";
import { listLocations } from "../../../identity/api";
import {
  fetchCriteriaFields,
  fetchHikeBudget,
  type BandConfig,
  type CriteriaField,
  type Criterion,
  type Cycle,
  type CycleConfig,
  type CycleUpdate,
  type FormType,
  type HikeBudget,
  type PeriodKey,
  type SectionConfig,
} from "../../api/cycleRun";
import { FIELD_CLASS, Field } from "./FormBits";

const METHOD_TITLES: Record<string, string> = {
  kra: "KRAs",
  goals: "Goals",
  competency: "Competencies",
  review_questions: "Review questions",
};

export const PERIODS: { key: PeriodKey; label: string }[] = [
  { key: "process", label: "Process period (required)" },
  { key: "self", label: "Self appraisal" },
  { key: "multi_rater_selection", label: "Multi-rater selection" },
  { key: "multi_rater_feedback", label: "Multi-rater feedback" },
  { key: "manager", label: "Manager review" },
  { key: "normalization", label: "Normalization" },
  { key: "hike", label: "Salary hike" },
  { key: "publish", label: "Publish" },
];

const ROLES = [
  { id: "employee", name: "Employee" },
  { id: "manager", name: "Manager" },
  { id: "hr_admin", name: "HR admin" },
  { id: "owner", name: "Owner" },
];

/** Steps 3 to 8 are frozen after Submit (D6); basic details, publish and periods are not. */
const EDITABLE_AFTER_SUBMIT = new Set(["basic", "publish", "periods"]);

export function stepIsFrozen(cycle: Cycle, key: string): boolean {
  return cycle.state !== "draft" && !EDITABLE_AFTER_SUBMIT.has(key);
}

interface Props {
  cycle: Cycle;
  stepKey: string;
  onSave: (body: CycleUpdate) => Promise<void>;
}

/** The editor for one wizard step. It sends only what the step owns; the server decides
 * whether the step is complete and what is still frozen. */
export function CycleStepEditor({ cycle, stepKey, onSave }: Props) {
  const frozen = stepIsFrozen(cycle, stepKey);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (body: CycleUpdate) => {
    setBusy(true);
    setError(null);
    try {
      await onSave(body);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  };
  const props = { cycle, frozen, busy, save };
  return (
    <div className="flex flex-col gap-4">
      {frozen && (
        <p className="m-0 rounded-card bg-surface-subtle px-4 py-3 text-body text-text-secondary">
          The cycle has been submitted: this step can no longer change.
        </p>
      )}
      {error && (
        <p role="alert" className="m-0 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      {stepKey === "basic" && <BasicStep {...props} />}
      {stepKey === "applicability" && <ApplicabilityStep {...props} />}
      {(stepKey === "self" || stepKey === "multi_rater" || stepKey === "manager") && (
        <ReviewStep {...props} reviewType={stepKey} />
      )}
      {stepKey === "ratings" && <RatingsStep {...props} />}
      {stepKey === "normalization" && <NormalizationStep {...props} />}
      {stepKey === "hike" && <HikeStep {...props} />}
      {stepKey === "publish" && <PublishStep {...props} />}
      {stepKey === "periods" && <PeriodsStep {...props} />}
    </div>
  );
}

interface StepProps {
  cycle: Cycle;
  frozen: boolean;
  busy: boolean;
  save: (body: CycleUpdate) => Promise<void>;
}

function SaveBar({ busy, frozen, onClick }: { busy: boolean; frozen: boolean; onClick: () => void }) {
  if (frozen) return null;
  return (
    <div className="flex justify-end">
      <Button variant="primary" disabled={busy} onClick={onClick}>
        Save step
      </Button>
    </div>
  );
}

function BasicStep({ cycle, busy, save }: StepProps) {
  const [name, setName] = useState(cycle.name);
  const [start, setStart] = useState(cycle.start_date);
  const [end, setEnd] = useState(cycle.end_date);
  const [note, setNote] = useState(cycle.note ?? "");
  const [doc, setDoc] = useState(cycle.guideline_document_url ?? "");
  const [norm, setNorm] = useState(cycle.config.modules.normalization);
  const [hike, setHike] = useState(cycle.config.modules.hike);
  const canChooseModules = cycle.state === "draft" && cycle.kind === "appraisal";
  return (
    <>
      <Field id="cy-name" label="Cycle name">
        <input id="cy-name" className={FIELD_CLASS} value={name} maxLength={150} onChange={(e) => setName(e.target.value)} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field id="cy-start" label="Appraisal period from (may be in the past)">
          <input id="cy-start" type="date" className={FIELD_CLASS} value={start} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field id="cy-end" label="to">
          <input id="cy-end" type="date" className={FIELD_CLASS} value={end} onChange={(e) => setEnd(e.target.value)} />
        </Field>
      </div>
      <Field id="cy-note" label="Note (optional)">
        <textarea id="cy-note" rows={2} className={FIELD_CLASS} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Field id="cy-doc" label="Guideline document (a stored file link)">
        <input id="cy-doc" className={FIELD_CLASS} value={doc} onChange={(e) => setDoc(e.target.value)} />
      </Field>
      {canChooseModules && (
        <div className="flex flex-col gap-2">
          <Toggle label="Include a normalization step" checked={norm} onChange={setNorm} />
          <Toggle label="Include a salary hike step" checked={hike} onChange={setHike} />
        </div>
      )}
      <SaveBar
        busy={busy}
        frozen={false}
        onClick={() =>
          void save({
            name,
            start_date: start,
            end_date: end,
            note: note || null,
            guideline_document_url: doc || null,
            ...(canChooseModules ? { config: { modules: { ...cycle.config.modules, normalization: norm, hike } } } : {}),
          })
        }
      />
    </>
  );
}

function ApplicabilityStep({ cycle, frozen, busy, save }: StepProps) {
  const [fields, setFields] = useState<CriteriaField[]>([]);
  const [criteria, setCriteria] = useState<Criterion[]>(cycle.applicability);
  const [currency, setCurrency] = useState(cycle.salary_currency ?? "");
  const [options, setOptions] = useState<Record<string, { id: string; name: string }[]>>({ role: ROLES });

  useEffect(() => {
    fetchCriteriaFields().then(setFields, () => setFields([]));
    listDepartments({ limit: 100 }).then(
      (p) => setOptions((o) => ({ ...o, department_id: p.items.map((d) => ({ id: d.id, name: d.name })) })),
      () => undefined,
    );
    listLocations().then(
      (l) => setOptions((o) => ({ ...o, location_id: l.map((x) => ({ id: x.id, name: x.name })) })),
      () => undefined,
    );
    listPeopleList("designations").then(
      (l) => setOptions((o) => ({ ...o, designation_id: l.map((x) => ({ id: x.id, name: x.name })) })),
      () => undefined,
    );
    listPeopleList("employment-types").then(
      (l) => setOptions((o) => ({ ...o, employment_type_id: l.map((x) => ({ id: x.id, name: x.name })) })),
      () => undefined,
    );
  }, []);

  const kindOf = (f: string) => fields.find((x) => x.field === f)?.kind ?? "list";
  const update = (i: number, patch: Partial<Criterion>) =>
    setCriteria((cs) => cs.map((c, j) => (j === i ? { ...c, ...patch } : c)));

  return (
    <>
      <p className="m-0 text-body text-text-secondary">
        Everyone who meets every criterion is in the cycle. With no criteria, everyone is. People can still be added or
        removed one by one in Manage User after Submit. {cycle.population} people match today.
      </p>
      <ul className="m-0 flex list-none flex-col gap-3 p-0">
        {criteria.map((c, i) => (
          <li key={i} className="grid grid-cols-1 gap-2 rounded-card border border-border p-3 md:grid-cols-3">
            <Select
              aria-label={`Criterion ${i + 1} field`}
              value={c.field}
              disabled={frozen}
              onChange={(e) => {
                const k = kindOf(e.target.value);
                update(i, { field: e.target.value, op: k === "date" ? "on_or_before" : "in", values: [] });
              }}
            >
              {fields.map((f) => (
                <option key={f.field} value={f.field}>
                  {f.label}
                </option>
              ))}
            </Select>
            {kindOf(c.field) === "date" ? (
              <>
                <Select
                  aria-label={`Criterion ${i + 1} condition`}
                  value={c.op}
                  disabled={frozen}
                  onChange={(e) => update(i, { op: e.target.value as Criterion["op"] })}
                >
                  <option value="on_or_before">on or before</option>
                  <option value="on_or_after">on or after</option>
                </Select>
                <input
                  type="date"
                  aria-label={`Criterion ${i + 1} date`}
                  className={FIELD_CLASS}
                  disabled={frozen}
                  value={c.values[0] ?? ""}
                  onChange={(e) => update(i, { values: e.target.value ? [e.target.value] : [] })}
                />
              </>
            ) : (
              <select
                multiple
                aria-label={`Criterion ${i + 1} values`}
                className={`${FIELD_CLASS} md:col-span-2`}
                disabled={frozen}
                value={c.values}
                onChange={(e) => update(i, { values: Array.from(e.target.selectedOptions).map((o) => o.value) })}
              >
                {(options[c.field] ?? []).map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </select>
            )}
            {!frozen && (
              <Button size="sm" variant="ghost" onClick={() => setCriteria((cs) => cs.filter((_, j) => j !== i))}>
                Remove
              </Button>
            )}
          </li>
        ))}
      </ul>
      {!frozen && (
        <div>
          <Button
            variant="secondary"
            onClick={() => setCriteria((cs) => [...cs, { field: "hire_date", op: "on_or_before", values: [] }])}
          >
            Add criteria
          </Button>
        </div>
      )}
      {cycle.config.modules.hike && (
        <Field id="cy-currency" label="Salary currency (required: salary hike is on)">
          <input
            id="cy-currency"
            className={FIELD_CLASS}
            maxLength={3}
            disabled={frozen}
            value={currency}
            onChange={(e) => setCurrency(e.target.value.toUpperCase())}
          />
        </Field>
      )}
      <SaveBar
        busy={busy}
        frozen={frozen}
        onClick={() =>
          void save({
            applicability: criteria.filter((c) => c.values.length > 0),
            ...(cycle.config.modules.hike ? { salary_currency: currency || null } : {}),
          })
        }
      />
    </>
  );
}

function ReviewStep({ cycle, frozen, busy, save, reviewType }: StepProps & { reviewType: FormType }) {
  const cfg = cycle.config;
  const [on, setOn] = useState(cfg.modules[reviewType]);
  const [sections, setSections] = useState<SectionConfig[]>(cfg.sections);
  const [mr, setMr] = useState(cfg.multi_rater);
  const [levels, setLevels] = useState(cfg.reviewer_levels);
  const [hideSelf, setHideSelf] = useState(cfg.hide_self_until_published);
  const mine = sections.filter((s) => s.review_type === reviewType).sort((a, b) => a.display_order - b.display_order);
  const setSection = (method: string, patch: Partial<SectionConfig>) =>
    setSections((ss) => ss.map((s) => (s.review_type === reviewType && s.method === method ? { ...s, ...patch } : s)));
  const label = { self: "Self appraisal", multi_rater: "Multi-rater review", manager: "Manager's review" }[reviewType];

  return (
    <>
      <Toggle label={`${label} is part of this cycle`} checked={on} disabled={frozen} onChange={setOn} />
      {on && (
        <ul className="m-0 flex list-none flex-col gap-3 p-0" aria-label={`${label} modules`}>
          {mine.map((s) => (
            <li key={s.method} className="flex flex-col gap-2 rounded-card border border-border p-3">
              <Toggle
                label={METHOD_TITLES[s.method] ?? s.method}
                checked={s.enabled}
                disabled={frozen}
                onChange={(v) => setSection(s.method, { enabled: v })}
              />
              {s.enabled && (
                <div className="flex flex-wrap gap-4 pl-2">
                  <Toggle label="Ratings" checked={s.has_ratings} disabled={frozen} onChange={(v) => setSection(s.method, { has_ratings: v })} />
                  <Toggle
                    label="Rating required"
                    checked={s.ratings_mandatory}
                    disabled={frozen || !s.has_ratings}
                    onChange={(v) => setSection(s.method, { ratings_mandatory: v })}
                  />
                  <Toggle label="Comments" checked={s.has_comments} disabled={frozen} onChange={(v) => setSection(s.method, { has_comments: v })} />
                  <Toggle
                    label="Comment required"
                    checked={s.comments_mandatory}
                    disabled={frozen || !s.has_comments}
                    onChange={(v) => setSection(s.method, { comments_mandatory: v })}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {on && reviewType === "multi_rater" && (
        <div className="grid grid-cols-2 gap-3">
          <Field id="mr-min" label="Minimum raters">
            <input id="mr-min" type="number" min={0} className={FIELD_CLASS} disabled={frozen} value={mr.min} onChange={(e) => setMr({ ...mr, min: Number(e.target.value) })} />
          </Field>
          <Field id="mr-max" label="Maximum raters">
            <input id="mr-max" type="number" min={0} className={FIELD_CLASS} disabled={frozen} value={mr.max} onChange={(e) => setMr({ ...mr, max: Number(e.target.value) })} />
          </Field>
          <Field id="mr-mode" label="Who can be a rater">
            <Select id="mr-mode" disabled={frozen} value={mr.mode} onChange={(e) => setMr({ ...mr, mode: e.target.value as "peer" | "360" })}>
              <option value="360">360 degree: anyone</option>
              <option value="peer">Peer to peer: same level</option>
            </Select>
          </Field>
          <Field id="mr-reach" label="Reach">
            <Select id="mr-reach" disabled={frozen} value={mr.reach} onChange={(e) => setMr({ ...mr, reach: e.target.value as "department" | "organization" })}>
              <option value="organization">All in organization</option>
              <option value="department">Within department</option>
            </Select>
          </Field>
          <Field id="mr-by" label="Raters chosen by">
            <Select id="mr-by" disabled={frozen} value={mr.selected_by} onChange={(e) => setMr({ ...mr, selected_by: e.target.value })}>
              <option value="employee_or_manager">Employee or reporting manager</option>
              <option value="manager_only">Reporting manager only</option>
            </Select>
          </Field>
          <Toggle
            label="Raters can read the self appraisal"
            checked={mr.can_view_self_appraisal}
            disabled={frozen}
            onChange={(v) => setMr({ ...mr, can_view_self_appraisal: v })}
          />
        </div>
      )}
      {on && reviewType === "manager" && (
        <div className="flex flex-col gap-3">
          <span className="text-caption text-text-secondary">Reviewer levels (resolved to named people at Start)</span>
          {levels.map((lv, i) => (
            <div key={lv.level_order} className="grid grid-cols-1 items-center gap-2 md:grid-cols-4">
              <span className="text-body text-text-primary">Level {lv.level_order}</span>
              <Select
                aria-label={`Level ${lv.level_order} reviewer`}
                disabled={frozen}
                value={`${lv.source}:${lv.depth}`}
                onChange={(e) => {
                  const [source, depth] = e.target.value.split(":");
                  setLevels((ls) => ls.map((l, j) => (j === i ? { ...l, source, depth: Number(depth) } : l)));
                }}
              >
                <option value="reporting_to:1">Reporting manager</option>
                <option value="reporting_to:2">Manager's manager</option>
                <option value="second_reporting_manager:1">Second reporting manager</option>
                <option value="department_head:1">Department head</option>
              </Select>
              <Toggle
                label="Needs approval"
                checked={lv.requires_approval}
                disabled={frozen}
                onChange={(v) => setLevels((ls) => ls.map((l, j) => (j === i ? { ...l, requires_approval: v } : l)))}
              />
              {!frozen && levels.length > 1 && (
                <Button size="sm" variant="ghost" onClick={() => setLevels((ls) => ls.filter((_, j) => j !== i).map((l, k) => ({ ...l, level_order: k + 1 })))}>
                  Remove
                </Button>
              )}
            </div>
          ))}
          {!frozen && (
            <div>
              <Button
                variant="secondary"
                onClick={() =>
                  setLevels((ls) => [...ls, { level_order: ls.length + 1, source: "reporting_to", depth: 1, requires_approval: false }])
                }
              >
                Add level
              </Button>
            </div>
          )}
          <Toggle
            label="Hide the self appraisal from reviewers until results are published"
            checked={hideSelf}
            disabled={frozen}
            onChange={setHideSelf}
          />
        </div>
      )}
      <SaveBar
        busy={busy}
        frozen={frozen}
        onClick={() => {
          const config: Partial<CycleConfig> = { modules: { ...cfg.modules, [reviewType]: on }, sections };
          if (reviewType === "multi_rater") config.multi_rater = mr;
          if (reviewType === "manager") {
            config.reviewer_levels = levels;
            config.hide_self_until_published = hideSelf;
          }
          void save({ config });
        }}
      />
    </>
  );
}

function RatingsStep({ cycle, frozen, busy, save }: StepProps) {
  const cfg = cycle.config;
  const [rating, setRating] = useState(cfg.rating);
  const [bands, setBands] = useState<BandConfig[]>(cfg.rating.bands);
  const [weightsOn, setWeightsOn] = useState(cfg.weights_enabled);
  const [weights, setWeights] = useState<Record<string, string>>(cfg.weights);
  const [includeEmpty, setIncludeEmpty] = useState(cfg.include_empty_modules);
  const [hide, setHide] = useState(cfg.hide_score);
  const [minLen, setMinLen] = useState(cfg.min_comment_length);
  const methods = Array.from(new Set(cfg.sections.filter((s) => s.enabled && s.has_ratings).map((s) => s.method)));
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <Field id="rt-max" label="Highest rating">
          <input id="rt-max" type="number" min={1} className={FIELD_CLASS} disabled={frozen} value={rating.scale_max} onChange={(e) => setRating({ ...rating, scale_max: e.target.value })} />
        </Field>
        <Field id="rt-places" label="Decimal places">
          <input id="rt-places" type="number" min={0} max={2} className={FIELD_CLASS} disabled={frozen} value={rating.decimal_places} onChange={(e) => setRating({ ...rating, decimal_places: Number(e.target.value) })} />
        </Field>
        <Toggle label="Allow N/A" checked={rating.allow_na} disabled={frozen} onChange={(v) => setRating({ ...rating, allow_na: v })} />
        <Toggle label="Round the final score to a whole number" checked={rating.round_off} disabled={frozen} onChange={(v) => setRating({ ...rating, round_off: v })} />
      </div>
      <span className="text-caption text-text-secondary">Rating bands</span>
      {bands.map((b, i) => (
        <div key={i} className="grid grid-cols-4 items-center gap-2">
          <input aria-label={`Band ${i + 1} name`} className={FIELD_CLASS} disabled={frozen} value={b.name} onChange={(e) => setBands((bs) => bs.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
          <input aria-label={`Band ${i + 1} from`} className={FIELD_CLASS} disabled={frozen} value={b.min} onChange={(e) => setBands((bs) => bs.map((x, j) => (j === i ? { ...x, min: e.target.value } : x)))} />
          <input aria-label={`Band ${i + 1} to`} className={FIELD_CLASS} disabled={frozen} value={b.max} onChange={(e) => setBands((bs) => bs.map((x, j) => (j === i ? { ...x, max: e.target.value } : x)))} />
          {!frozen && (
            <Button size="sm" variant="ghost" onClick={() => setBands((bs) => bs.filter((_, j) => j !== i))}>
              Remove
            </Button>
          )}
        </div>
      ))}
      {!frozen && (
        <div>
          <Button variant="secondary" onClick={() => setBands((bs) => [...bs, { name: "", min: "", max: "" }])}>
            Add band
          </Button>
        </div>
      )}
      <Toggle label="Weight the modules" checked={weightsOn} disabled={frozen} onChange={setWeightsOn} />
      {weightsOn &&
        methods.map((m) => (
          <Field key={m} id={`w-${m}`} label={`${METHOD_TITLES[m] ?? m} weight (%)`}>
            <input id={`w-${m}`} type="number" min={0} max={100} className={FIELD_CLASS} disabled={frozen} value={weights[m] ?? ""} onChange={(e) => setWeights({ ...weights, [m]: e.target.value })} />
          </Field>
        ))}
      <Toggle label="A module with no data counts as zero" checked={includeEmpty} disabled={frozen} onChange={setIncludeEmpty} />
      <Toggle label="Hide the score from the appraisee" checked={hide.appraisee} disabled={frozen} onChange={(v) => setHide({ ...hide, appraisee: v })} />
      <Toggle label="Hide the score from multi-raters" checked={hide.multi_rater} disabled={frozen} onChange={(v) => setHide({ ...hide, multi_rater: v })} />
      <Toggle label="Hide the score from reviewers" checked={hide.reviewer} disabled={frozen} onChange={(v) => setHide({ ...hide, reviewer: v })} />
      <Field id="rt-min" label="Minimum comment length (characters)">
        <input id="rt-min" type="number" min={0} className={FIELD_CLASS} disabled={frozen} value={minLen} onChange={(e) => setMinLen(Number(e.target.value))} />
      </Field>
      <SaveBar
        busy={busy}
        frozen={frozen}
        onClick={() =>
          void save({
            config: {
              rating: { ...rating, bands },
              weights_enabled: weightsOn,
              weights: weightsOn ? Object.fromEntries(Object.entries(weights).filter(([, v]) => v !== "")) : {},
              include_empty_modules: includeEmpty,
              hide_score: hide,
              min_comment_length: minLen,
            },
          })
        }
      />
    </>
  );
}

function NormalizationStep({ cycle, frozen, busy, save }: StepProps) {
  const bands = cycle.config.rating.bands;
  const [dist, setDist] = useState<Record<string, string>>(
    Object.fromEntries(bands.map((b) => [b.name, String(cycle.config.normalization_distribution[b.name] ?? "")])),
  );
  return (
    <>
      <p className="m-0 text-body text-text-secondary">The ideal share of people per band. It must total 100%.</p>
      {bands.map((b) => (
        <Field key={b.name} id={`n-${b.name}`} label={`${b.name} (%)`}>
          <input id={`n-${b.name}`} type="number" min={0} max={100} className={FIELD_CLASS} disabled={frozen} value={dist[b.name] ?? ""} onChange={(e) => setDist({ ...dist, [b.name]: e.target.value })} />
        </Field>
      ))}
      <SaveBar
        busy={busy}
        frozen={frozen}
        onClick={() =>
          void save({
            config: {
              normalization_distribution: Object.fromEntries(Object.entries(dist).filter(([, v]) => v !== "")),
            },
          })
        }
      />
    </>
  );
}

function HikeStep({ cycle, frozen, busy, save }: StepProps) {
  const [pct, setPct] = useState(cycle.default_hike_percent ?? "");
  const [budget, setBudget] = useState<HikeBudget | null>(null);
  const [budgetError, setBudgetError] = useState<string | null>(null);

  useEffect(() => {
    if (pct === "" || Number.isNaN(Number(pct))) {
      setBudget(null);
      return;
    }
    const t = setTimeout(() => {
      fetchHikeBudget(cycle.id, pct).then(
        (b) => {
          setBudget(b);
          setBudgetError(null);
        },
        (err) => setBudgetError(parseApiError(err).message),
      );
    }, 300);
    return () => clearTimeout(t);
  }, [pct, cycle.id]);

  return (
    <>
      <Field id="hk-pct" label="Default hike percentage">
        <input id="hk-pct" type="number" min={0} max={100} step="0.01" className={FIELD_CLASS} disabled={frozen} value={pct} onChange={(e) => setPct(e.target.value)} />
      </Field>
      {budgetError && <p className="m-0 text-body text-danger">{budgetError}</p>}
      {budget && (
        <dl className="m-0 grid grid-cols-3 gap-3" aria-label="Hike budget">
          <div className="rounded-card bg-surface-subtle p-3">
            <dt className="text-caption text-text-secondary">Total salary of {budget.population} people</dt>
            <dd className="m-0 text-section font-semibold text-text-primary">
              {budget.currency ?? ""} {budget.total_salary}
            </dd>
          </div>
          <div className="rounded-card bg-surface-subtle p-3">
            <dt className="text-caption text-text-secondary">Total hike</dt>
            <dd className="m-0 text-section font-semibold text-text-primary">
              {budget.currency ?? ""} {budget.total_hike}
            </dd>
          </div>
          <div className="rounded-card bg-surface-subtle p-3">
            <dt className="text-caption text-text-secondary">Estimated total after</dt>
            <dd className="m-0 text-section font-semibold text-text-primary">
              {budget.currency ?? ""} {budget.total_after}
            </dd>
          </div>
          {budget.without_salary > 0 && (
            <p className="col-span-3 m-0 text-caption text-warning">
              {budget.without_salary} people have no salary on record and are not in these totals.
            </p>
          )}
        </dl>
      )}
      <SaveBar busy={busy} frozen={frozen} onClick={() => void save({ default_hike_percent: pct === "" ? null : pct })} />
    </>
  );
}

function PublishStep({ cycle, busy, save }: StepProps) {
  const [mode, setMode] = useState(cycle.config.publish.mode);
  const [lock, setLock] = useState(cycle.rating_lock);
  const [anon, setAnon] = useState(cycle.anonymity_allowed);
  return (
    <>
      <Field id="pb-mode" label="Publish results">
        <Select id="pb-mode" value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="manual">Manually</option>
          <option value="automatic">Automatically</option>
        </Select>
      </Field>
      <Toggle label="Lock the rating word to the score (recommended)" checked={lock} onChange={setLock} />
      <Toggle label="Raters may choose to stay anonymous" checked={anon} onChange={setAnon} />
      <SaveBar
        busy={busy}
        frozen={false}
        onClick={() =>
          void save({ config: { publish: { ...cycle.config.publish, mode } }, rating_lock: lock, anonymity_allowed: anon })
        }
      />
    </>
  );
}

function PeriodsStep({ cycle, busy, save }: StepProps) {
  const [periods, setPeriods] = useState<Record<string, { start: string; end: string }>>(() =>
    Object.fromEntries(PERIODS.map((p) => [p.key, cycle.periods[p.key] ?? { start: "", end: "" }])),
  );
  const [push, setPush] = useState(cycle.hike_push_at ? cycle.hike_push_at.slice(0, 16) : "");
  const set = (key: string, part: "start" | "end", v: string) =>
    setPeriods((ps) => ({ ...ps, [key]: { ...ps[key], [part]: v } }));
  return (
    <>
      <p className="m-0 text-body text-text-secondary">
        {/* cycle_service.py: the periods step also needs hike_push_at when the hike module is on. */}
        {cycle.config.modules.hike
          ? "The process period and the hike push date and time are required."
          : "Only the process period is required."}{" "}
        A blank period means that activity is open for the whole process period.
        Missing a deadline locks the activity; the person may then request an extension.
      </p>
      {PERIODS.map((p) => (
        <div key={p.key} className="grid grid-cols-1 items-end gap-2 md:grid-cols-3">
          <span className="text-body text-text-primary">{p.label}</span>
          <input type="date" aria-label={`${p.label} from`} className={FIELD_CLASS} value={periods[p.key].start} onChange={(e) => set(p.key, "start", e.target.value)} />
          <input type="date" aria-label={`${p.label} to`} className={FIELD_CLASS} value={periods[p.key].end} onChange={(e) => set(p.key, "end", e.target.value)} />
        </div>
      ))}
      {cycle.config.modules.hike && (
        <Field id="pd-push" label="Hike push date and time (UTC) (required): the approved hike becomes a salary revision then">
          <input id="pd-push" type="datetime-local" className={FIELD_CLASS} value={push} onChange={(e) => setPush(e.target.value)} />
        </Field>
      )}
      <SaveBar
        busy={busy}
        frozen={false}
        onClick={() =>
          void save({
            periods: Object.fromEntries(
              PERIODS.map((p) => {
                const v = periods[p.key];
                return [p.key, v.start && v.end ? v : null];
              }),
            ),
            ...(cycle.config.modules.hike ? { hike_push_at: push ? `${push}:00Z` : null } : {}),
          })
        }
      />
    </>
  );
}
