import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Drawer, FormRow, Select, Toggle } from "../../../shared/ui";
import { fieldErrorsFromDetails, parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import {
  EVALUATION_METHODS,
  createAppraisalTemplate,
  getAppraisalTemplate,
  getRatingBands,
  getReviewerLevels,
  getTemplateSections,
  getTemplateWeights,
  saveRatingBands,
  saveReviewerLevels,
  saveTemplateSections,
  saveTemplateWeights,
  updateAppraisalTemplate,
  type EvaluationMethod,
  type RatingBand,
  type ReviewType,
  type ReviewerLevel,
  type TemplateSection,
  type TemplateSettings,
} from "../templateApi";

/** The seven steps of PERFORMANCE_SPEC section 2. Steps 3 and 6 exist only
 * when switched on in step 1, so the stepper shows six or seven. */
type StepId = "basics" | "self" | "multi_rater" | "manager" | "ratings" | "normalization" | "publish";

const STEP_LABEL: Record<StepId, string> = {
  basics: "Basic details",
  self: "Self appraisal",
  multi_rater: "Multi-rater",
  manager: "Manager review",
  ratings: "Ratings",
  normalization: "Normalization",
  publish: "Publish configuration",
};

/** Which step owns a field the server rejected, so the error shows beside it. */
const FIELD_STEP: Record<string, StepId> = {
  name: "basics",
  description: "basics",
  sections: "self",
  guideline_document_url: "self",
  multi_rater_min: "multi_rater",
  multi_rater_max: "multi_rater",
  reviewer_levels: "manager",
  rating_bands: "ratings",
  rating_decimal_places: "ratings",
  weights: "ratings",
  normalization_distribution: "normalization",
};

export const DEFAULT_SETTINGS: TemplateSettings = {
  name: "",
  description: null,
  includes_self_review: true,
  includes_multi_rater: false,
  includes_manager_review: true,
  includes_normalization: false,
  is_active: true,
  multi_rater_selected_by: "employee_or_manager",
  multi_rater_min: 0,
  multi_rater_max: 5,
  multi_rater_add_reportees_default: false,
  multi_rater_can_view_self_appraisal: false,
  weights_enabled: false,
  rating_type: "stars",
  rating_decimal_places: 1,
  rating_allow_na: false,
  restrict_editing_final_rating: false,
  normalization_distribution: null,
  publish_mode: "manual",
  allow_employee_feedback: false,
  round_off_score: false,
  hide_score_from_appraisee: false,
  hide_score_from_multi_raters: false,
  hide_score_from_reviewers: false,
  include_empty_modules: true,
  show_rating_guideline: false,
};

type Grid = Record<EvaluationMethod, Omit<TemplateSection, "review_type" | "method" | "guideline_document_url">>;

function emptyGrid(): Grid {
  const grid = {} as Grid;
  EVALUATION_METHODS.forEach((m, i) => {
    grid[m.id] = {
      enabled: false,
      has_ratings: true,
      has_comments: true,
      ratings_mandatory: false,
      comments_mandatory: false,
      display_order: i,
    };
  });
  return grid;
}

const REVIEW_TYPES: ReviewType[] = ["self", "multi_rater", "manager"];

const inputClass =
  "w-full rounded-md border border-border bg-surface px-3 py-2 text-body disabled:opacity-60";

export function TemplateWizard({
  open,
  templateId,
  onClose,
}: {
  open: boolean;
  /** Null creates a new template. */
  templateId: string | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const canConfigure = useCan("performance.cycles", "configure", "company");
  const [savedId, setSavedId] = useState<string | null>(templateId);
  const [settings, setSettings] = useState<TemplateSettings>(DEFAULT_SETTINGS);
  const [grids, setGrids] = useState<Record<ReviewType, Grid>>({
    self: emptyGrid(),
    multi_rater: emptyGrid(),
    manager: emptyGrid(),
  });
  const [guideline, setGuideline] = useState("");
  const [levels, setLevels] = useState<ReviewerLevel[]>([
    { level_order: 1, source: "reporting_to", depth: 1, requires_approval: false },
  ]);
  const [bands, setBands] = useState<RatingBand[]>([]);
  const [weights, setWeights] = useState<Partial<Record<EvaluationMethod, string>>>({});
  const [distribution, setDistribution] = useState<Record<string, string>>({});
  const [cycleCount, setCycleCount] = useState(0);
  const [step, setStep] = useState<StepId>("basics");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(false);

  // A view grant, or a template already used by a cycle, opens read-only.
  const readOnly = !canConfigure;
  const structureLocked = cycleCount > 0;

  useEffect(() => {
    if (!open) return;
    setSavedId(templateId);
    setStep("basics");
    setErrors({});
    setFormError(null);
    if (!templateId) {
      setSettings(DEFAULT_SETTINGS);
      setGrids({ self: emptyGrid(), multi_rater: emptyGrid(), manager: emptyGrid() });
      setGuideline("");
      setLevels([{ level_order: 1, source: "reporting_to", depth: 1, requires_approval: false }]);
      setBands([]);
      setWeights({});
      setDistribution({});
      setCycleCount(0);
      return;
    }
    let cancelled = false;
    setLoading(true);
    Promise.all([
      getAppraisalTemplate(templateId),
      getTemplateSections(templateId),
      getReviewerLevels(templateId),
      getRatingBands(templateId),
      getTemplateWeights(templateId),
    ])
      .then(([t, secs, lvls, bnds, wts]) => {
        if (cancelled) return;
        const { id: _id, company_id: _c, created_at: _ca, cycle_count, ...rest } = t;
        setSettings({ ...DEFAULT_SETTINGS, ...rest });
        setCycleCount(cycle_count);
        const next = { self: emptyGrid(), multi_rater: emptyGrid(), manager: emptyGrid() };
        for (const s of secs) {
          next[s.review_type][s.method] = {
            enabled: s.enabled,
            has_ratings: s.has_ratings,
            has_comments: s.has_comments,
            ratings_mandatory: s.ratings_mandatory,
            comments_mandatory: s.comments_mandatory,
            display_order: s.display_order,
          };
          if (s.review_type === "self" && s.guideline_document_url) {
            setGuideline(s.guideline_document_url);
          }
        }
        setGrids(next);
        if (lvls.length) setLevels(lvls);
        setBands(bnds);
        setWeights(Object.fromEntries(wts.map((w) => [w.method, String(w.weight)])));
        setDistribution(
          Object.fromEntries(
            Object.entries(t.normalization_distribution ?? {}).map(([k, v]) => [k, String(v)]),
          ),
        );
      })
      .catch((err) => !cancelled && setFormError(parseApiError(err).message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [open, templateId]);

  const steps = useMemo<StepId[]>(
    () =>
      [
        "basics",
        "self",
        settings.includes_multi_rater ? "multi_rater" : null,
        "manager",
        "ratings",
        settings.includes_normalization ? "normalization" : null,
        "publish",
      ].filter((s): s is StepId => s !== null),
    [settings.includes_multi_rater, settings.includes_normalization],
  );
  const position = Math.max(0, steps.indexOf(step));

  function set<K extends keyof TemplateSettings>(key: K, value: TemplateSettings[K]) {
    setSettings((s) => ({ ...s, [key]: value }));
  }

  function sectionsPayload(): TemplateSection[] {
    const items: TemplateSection[] = [];
    for (const rt of REVIEW_TYPES) {
      if (rt === "multi_rater" && !settings.includes_multi_rater) continue;
      for (const m of EVALUATION_METHODS) {
        const row = grids[rt][m.id];
        if (!row.enabled) continue;
        items.push({
          ...row,
          review_type: rt,
          method: m.id,
          guideline_document_url: rt === "self" && guideline.trim() ? guideline.trim() : null,
        });
      }
    }
    return items;
  }

  function showError(err: unknown) {
    const parsed = parseApiError(err);
    const field =
      (typeof parsed.details?.field === "string" ? parsed.details.field : null) ??
      Object.keys(fieldErrorsFromDetails(parsed.details))[0] ??
      null;
    if (field && FIELD_STEP[field]) {
      setErrors({ [field]: parsed.message });
      setFormError(null);
      setStep(FIELD_STEP[field]);
    } else {
      setErrors({});
      setFormError(parsed.message);
    }
  }

  async function save() {
    setSaving(true);
    setErrors({});
    setFormError(null);
    const payload: TemplateSettings = {
      ...settings,
      normalization_distribution: settings.includes_normalization ? distribution : null,
    };
    try {
      let id = savedId;
      if (id) {
        // The server refuses only structure fields that actually change, so the
        // full payload is safe for a template in use (its structure inputs are
        // disabled and still hold the stored values).
        await updateAppraisalTemplate(id, payload);
      } else {
        id = (await createAppraisalTemplate(payload)).id;
        // Keep the id: a later step's error re-saves this template, never a second one.
        setSavedId(id);
      }
      if (!structureLocked) {
        await saveTemplateSections(id, sectionsPayload());
        await saveReviewerLevels(id, levels);
        await saveRatingBands(
          id,
          bands.map((b, i) => ({ ...b, display_order: i })),
        );
        await saveTemplateWeights(
          id,
          settings.weights_enabled
            ? EVALUATION_METHODS.filter((m) => weights[m.id]?.trim()).map((m) => ({
                method: m.id,
                weight: weights[m.id] as string,
              }))
            : [],
        );
      }
      await qc.invalidateQueries({ queryKey: ["performance", "templates"] });
      onClose();
    } catch (err) {
      showError(err);
    } finally {
      setSaving(false);
    }
  }

  const disabled = readOnly || structureLocked;

  function grid(rt: ReviewType) {
    return (
      <table className="w-full text-sm">
        <caption className="sr-only">{STEP_LABEL[rt === "self" ? "self" : rt]} methods</caption>
        <thead>
          <tr className="text-left text-text-secondary">
            <th scope="col">Method</th>
            <th scope="col">On</th>
            <th scope="col">Ratings</th>
            <th scope="col">Ratings mandatory</th>
            <th scope="col">Comments</th>
            <th scope="col">Comments mandatory</th>
          </tr>
        </thead>
        <tbody>
          {EVALUATION_METHODS.map((m) => {
            const row = grids[rt][m.id];
            const flip = (key: keyof Grid[EvaluationMethod]) => (v: boolean) =>
              setGrids((g) => ({ ...g, [rt]: { ...g[rt], [m.id]: { ...g[rt][m.id], [key]: v } } }));
            return (
              <tr key={m.id}>
                <th scope="row" className="font-medium">{m.label}</th>
                <td><Toggle checked={row.enabled} onChange={flip("enabled")} label={`${m.label} on`} disabled={disabled} /></td>
                <td><Toggle checked={row.has_ratings} onChange={flip("has_ratings")} label={`${m.label} ratings`} disabled={disabled || !row.enabled} /></td>
                <td><Toggle checked={row.ratings_mandatory} onChange={flip("ratings_mandatory")} label={`${m.label} ratings mandatory`} disabled={disabled || !row.enabled || !row.has_ratings} /></td>
                <td><Toggle checked={row.has_comments} onChange={flip("has_comments")} label={`${m.label} comments`} disabled={disabled || !row.enabled} /></td>
                <td><Toggle checked={row.comments_mandatory} onChange={flip("comments_mandatory")} label={`${m.label} comments mandatory`} disabled={disabled || !row.enabled || !row.has_comments} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    );
  }

  function field(id: string, label: string, control: ReactNode, required = false) {
    return (
      <FormRow label={label} htmlFor={id} error={errors[id]} required={required}>
        {control}
      </FormRow>
    );
  }

  const body: Record<StepId, ReactNode> = {
    basics: (
      <div className="flex flex-col gap-2">
        {field(
          "name",
          "Template name",
          <input id="name" className={inputClass} value={settings.name} disabled={readOnly} onChange={(e) => set("name", e.target.value)} />,
          true,
        )}
        {field(
          "description",
          "Description",
          <input id="description" className={inputClass} value={settings.description ?? ""} disabled={readOnly} onChange={(e) => set("description", e.target.value || null)} />,
        )}
        <Toggle checked={settings.includes_self_review} onChange={(v) => set("includes_self_review", v)} label="Include self appraisal" disabled={disabled} />
        <Toggle checked={settings.includes_multi_rater} onChange={(v) => set("includes_multi_rater", v)} label="Include multi-rater review" disabled={disabled} />
        <Toggle checked={settings.includes_manager_review} onChange={(v) => set("includes_manager_review", v)} label="Include manager review" disabled={disabled} />
        <Toggle checked={settings.includes_normalization} onChange={(v) => set("includes_normalization", v)} label="Run normalization afterwards" disabled={disabled} />
      </div>
    ),
    self: (
      <div className="flex flex-col gap-3">
        {grid("self")}
        {errors.sections ? <p role="alert" className="text-caption text-danger m-0">{errors.sections}</p> : null}
        {field(
          "guideline_document_url",
          "Guideline document link",
          <input id="guideline_document_url" className={inputClass} placeholder="/files/…" value={guideline} disabled={disabled} onChange={(e) => setGuideline(e.target.value)} />,
        )}
      </div>
    ),
    multi_rater: (
      <div className="flex flex-col gap-3">
        {grid("multi_rater")}
        <Toggle checked={settings.multi_rater_add_reportees_default} onChange={(v) => set("multi_rater_add_reportees_default", v)} label="Add reportees as raters by default" disabled={disabled} />
        {field(
          "multi_rater_selected_by",
          "Raters chosen by",
          <Select id="multi_rater_selected_by" value={settings.multi_rater_selected_by} disabled={disabled} onChange={(e) => set("multi_rater_selected_by", e.target.value as TemplateSettings["multi_rater_selected_by"])}>
            <option value="employee_or_manager">Employee or reporting manager</option>
            <option value="manager_only">Reporting manager only</option>
          </Select>,
        )}
        {field(
          "multi_rater_min",
          "Minimum raters",
          <input id="multi_rater_min" type="number" min={0} className={inputClass} value={settings.multi_rater_min} disabled={disabled} onChange={(e) => set("multi_rater_min", Number(e.target.value))} />,
        )}
        {field(
          "multi_rater_max",
          "Maximum raters",
          <input id="multi_rater_max" type="number" min={0} className={inputClass} value={settings.multi_rater_max} disabled={disabled} onChange={(e) => set("multi_rater_max", Number(e.target.value))} />,
        )}
        <Toggle checked={settings.multi_rater_can_view_self_appraisal} onChange={(v) => set("multi_rater_can_view_self_appraisal", v)} label="Raters can view the self appraisal" disabled={disabled} />
      </div>
    ),
    manager: (
      <div className="flex flex-col gap-3">
        {grid("manager")}
        <p className="m-0 text-text-secondary">
          {levels.length} level(s) of Reporting To
        </p>
        <ul aria-label="Reviewer levels" className="flex flex-col gap-2 m-0 p-0 list-none">
          {levels.map((lvl, i) => (
            <li key={lvl.level_order} className="flex items-center gap-3">
              <span>Level {lvl.level_order}: Reporting To, depth</span>
              <input
                aria-label={`Level ${lvl.level_order} depth`}
                type="number"
                min={1}
                className="w-20 rounded-md border border-border px-2 py-1"
                value={lvl.depth}
                disabled={disabled}
                onChange={(e) =>
                  setLevels((ls) => ls.map((l, j) => (j === i ? { ...l, depth: Number(e.target.value) } : l)))
                }
              />
              {!disabled && levels.length > 1 ? (
                <Button size="sm" variant="secondary" onClick={() => setLevels((ls) => ls.filter((_, j) => j !== i).map((l, j) => ({ ...l, level_order: j + 1 })))}>
                  Remove level {lvl.level_order}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
        {errors.reviewer_levels ? <p role="alert" className="text-caption text-danger m-0">{errors.reviewer_levels}</p> : null}
        {!disabled ? (
          <Button size="sm" variant="secondary" onClick={() => setLevels((ls) => [...ls, { level_order: ls.length + 1, source: "reporting_to", depth: 1, requires_approval: false }])}>
            Add reviewer level
          </Button>
        ) : null}
        <Toggle
          checked={levels.length > 0 && levels[levels.length - 1].requires_approval}
          onChange={(v) => setLevels((ls) => ls.map((l, j) => ({ ...l, requires_approval: v && j === ls.length - 1 })))}
          label="Review approval at the final level only"
          disabled={disabled}
        />
      </div>
    ),
    ratings: (
      <div className="flex flex-col gap-3">
        {field(
          "rating_type",
          "Rating type",
          <Select id="rating_type" value={settings.rating_type ?? "stars"} disabled={disabled} onChange={(e) => set("rating_type", e.target.value)}>
            <option value="stars">Stars</option>
            <option value="numeric">Numeric</option>
          </Select>,
        )}
        {field(
          "rating_decimal_places",
          "Decimal places",
          <input id="rating_decimal_places" type="number" min={0} max={2} className={inputClass} value={settings.rating_decimal_places ?? 1} disabled={disabled} onChange={(e) => set("rating_decimal_places", Number(e.target.value))} />,
        )}
        <Toggle checked={settings.rating_allow_na} onChange={(v) => set("rating_allow_na", v)} label="Allow N/A" disabled={disabled} />
        <Toggle checked={settings.restrict_editing_final_rating} onChange={(v) => set("restrict_editing_final_rating", v)} label="Restrict editing the calculated final rating" disabled={disabled} />

        <fieldset className="border border-border rounded-md p-3">
          <legend className="font-medium">Rating bands</legend>
          <ul aria-label="Rating bands" className="flex flex-col gap-2 m-0 p-0 list-none">
            {bands.map((b, i) => (
              <li key={i} className="flex items-center gap-2">
                <input aria-label={`Band ${i + 1} name`} className="rounded-md border border-border px-2 py-1" value={b.name} disabled={disabled} onChange={(e) => setBands((bs) => bs.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
                <input aria-label={`Band ${i + 1} from`} className="w-20 rounded-md border border-border px-2 py-1" value={b.min_score} disabled={disabled} onChange={(e) => setBands((bs) => bs.map((x, j) => (j === i ? { ...x, min_score: e.target.value } : x)))} />
                <input aria-label={`Band ${i + 1} to`} className="w-20 rounded-md border border-border px-2 py-1" value={b.max_score} disabled={disabled} onChange={(e) => setBands((bs) => bs.map((x, j) => (j === i ? { ...x, max_score: e.target.value } : x)))} />
                {!disabled ? (
                  <Button size="sm" variant="secondary" onClick={() => setBands((bs) => bs.filter((_, j) => j !== i))}>
                    Remove band {i + 1}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
          {errors.rating_bands ? <p role="alert" className="text-caption text-danger m-0">{errors.rating_bands}</p> : null}
          {!disabled ? (
            <Button size="sm" variant="secondary" onClick={() => setBands((bs) => [...bs, { name: "", min_score: "", max_score: "", display_order: bs.length }])}>
              Add band
            </Button>
          ) : null}
        </fieldset>

        <fieldset className="border border-border rounded-md p-3">
          <legend className="font-medium">Module weight</legend>
          <Toggle checked={settings.weights_enabled} onChange={(v) => set("weights_enabled", v)} label="Weight each module toward the overall rating" disabled={disabled} />
          {settings.weights_enabled
            ? EVALUATION_METHODS.map((m) => (
                <FormRow key={m.id} label={`${m.label} weight (%)`} htmlFor={`weight_${m.id}`}>
                  <input id={`weight_${m.id}`} className={inputClass} inputMode="decimal" value={weights[m.id] ?? ""} disabled={disabled} onChange={(e) => setWeights((w) => ({ ...w, [m.id]: e.target.value }))} />
                </FormRow>
              ))
            : null}
          {errors.weights ? <p role="alert" className="text-caption text-danger m-0">{errors.weights}</p> : null}
        </fieldset>

        <fieldset className="border border-border rounded-md p-3 flex flex-col gap-2">
          <legend className="font-medium">Advanced</legend>
          <Toggle checked={settings.round_off_score} onChange={(v) => set("round_off_score", v)} label="Round off the score to a whole number" disabled={disabled} />
          <Toggle checked={settings.hide_score_from_appraisee} onChange={(v) => set("hide_score_from_appraisee", v)} label="Hide the final and average score from the appraisee" disabled={readOnly} />
          <Toggle checked={settings.hide_score_from_multi_raters} onChange={(v) => set("hide_score_from_multi_raters", v)} label="Hide the score from multi-raters" disabled={readOnly} />
          <Toggle checked={settings.hide_score_from_reviewers} onChange={(v) => set("hide_score_from_reviewers", v)} label="Hide the score from reviewers" disabled={readOnly} />
          <Toggle checked={settings.include_empty_modules} onChange={(v) => set("include_empty_modules", v)} label="Include modules with no data in the calculation" disabled={disabled} />
          <Toggle checked={settings.show_rating_guideline} onChange={(v) => set("show_rating_guideline", v)} label="Show the rating guideline on the review page" disabled={readOnly} />
        </fieldset>
      </div>
    ),
    normalization: (
      <div className="flex flex-col gap-2">
        <p className="m-0 text-text-secondary">Ideal rating distribution across the bands (must total 100%).</p>
        {bands.filter((b) => b.name.trim()).length === 0 ? (
          <p className="m-0">Add rating bands in the Ratings step first.</p>
        ) : (
          bands
            .filter((b) => b.name.trim())
            .map((b) => (
              <FormRow key={b.name} label={`${b.name} (%)`} htmlFor={`norm_${b.name}`}>
                <input id={`norm_${b.name}`} className={inputClass} inputMode="decimal" value={distribution[b.name] ?? ""} disabled={disabled} onChange={(e) => setDistribution((d) => ({ ...d, [b.name]: e.target.value }))} />
              </FormRow>
            ))
        )}
        {errors.normalization_distribution ? (
          <p role="alert" className="text-caption text-danger m-0">{errors.normalization_distribution}</p>
        ) : null}
      </div>
    ),
    publish: (
      <div className="flex flex-col gap-3">
        {field(
          "publish_mode",
          "Publish results",
          <Select id="publish_mode" value={settings.publish_mode} disabled={readOnly} onChange={(e) => set("publish_mode", e.target.value as TemplateSettings["publish_mode"])}>
            <option value="manual">Manually</option>
            <option value="automatic">Automatically</option>
          </Select>,
        )}
        <Toggle checked={settings.allow_employee_feedback} onChange={(v) => set("allow_employee_feedback", v)} label="Employee can give feedback on the appraisal afterwards" disabled={readOnly} />
      </div>
    ),
  };

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={templateId ? settings.name || "Appraisal template" : "New appraisal template"}
      description={
        structureLocked
          ? `Used by ${cycleCount} cycle(s): only the name, description and visibility switches can change. Duplicate it to change the rest.`
          : undefined
      }
    >
      {loading ? (
        <p role="status">Loading template…</p>
      ) : (
        <div className="flex flex-col gap-4">
          <ol aria-label="Wizard steps" className="flex flex-col gap-1 border-b border-border pb-3 m-0 p-0 list-none">
            {steps.map((s, i) => (
              <li key={s}>
                <button
                  type="button"
                  aria-current={s === step ? "step" : undefined}
                  onClick={() => setStep(s)}
                  className={`text-left text-xs px-2 py-1 rounded ${
                    s === step ? "bg-primary-subtle text-primary font-semibold" : "text-text-primary hover:bg-surface-muted"
                  }`}
                >
                  {i + 1}. {STEP_LABEL[s]}
                </button>
              </li>
            ))}
          </ol>

          <section aria-label={STEP_LABEL[step]}>{body[step]}</section>

          {formError ? (
            <p role="alert" className="text-caption text-danger m-0">{formError}</p>
          ) : null}

          <div className="flex justify-between pt-2">
            {position > 0 ? (
              <Button variant="secondary" onClick={() => setStep(steps[position - 1])}>
                Back
              </Button>
            ) : (
              <span />
            )}
            {position < steps.length - 1 ? (
              <Button variant="primary" onClick={() => setStep(steps[position + 1])}>
                Next
              </Button>
            ) : !readOnly ? (
              <Button variant="primary" disabled={saving} onClick={() => void save()}>
                {saving ? "Saving…" : "Save template"}
              </Button>
            ) : null}
          </div>
        </div>
      )}
    </Drawer>
  );
}
