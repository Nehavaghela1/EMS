import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  DataTable,
  Drawer,
  EmptyState,
  FormRow,
  PageShell,
  Select,
  type DataTableColumn,
} from "../../../shared/ui";
import { useCan } from "../../../app/useCan";
import { useMoney } from "../../../shared/hooks/useMoney";
import { parseApiError } from "../../../shared/api/errors";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import {
  chargeAssetDamage,
  createAssetCategory,
  listAssetCategories,
  listAssetDamages,
  listAssetHeads,
  listAssetReturnInbox,
  listAssetsWithValue,
  listMyAssetReturns,
  listMyAssets,
  respondToAssetReturn,
  submitAssetReturn,
  updateAssetCategory,
  waiveAssetDamage,
  type AssetAssignmentItem,
  type AssetCategory,
  type AssetDamageCase,
  type AssetReturn,
  type AssetWithValue,
  type DefectLevel,
} from "../assetApi";

/**
 * Package 6 asset screens: the employee's own assets and return form, the head's
 * approvals inbox, the category list, the damage decision queue and the depreciation view.
 * Every amount shown here is the server's figure; nothing is computed on the page.
 */

const INPUT = "w-full rounded-md border border-border bg-surface px-3 py-2 text-body";
const PHOTO_TYPES = "image/jpeg,image/png";

function ErrorLine({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
      {error}
    </p>
  );
}

const STATUS_LABEL: Record<AssetReturn["status"], string> = {
  submitted: "Waiting for approval",
  approved: "Approved",
  rejected: "Rejected",
};

const DEFECT_LABEL: Record<DefectLevel, string> = {
  minor: "Minor",
  moderate: "Moderate",
  major: "Major",
  beyond_repair: "Beyond repair",
};

// --- My assets ----------------------------------------------------------------------

export function MyAssetsPage() {
  const qc = useQueryClient();
  const [target, setTarget] = useState<AssetAssignmentItem | null>(null);
  const [headId, setHeadId] = useState("");
  const [note, setNote] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);

  const mine = useQuery({ queryKey: ["assets", "my"], queryFn: listMyAssets });
  const returns = useQuery({ queryKey: ["assets", "my", "returns"], queryFn: listMyAssetReturns });
  const heads = useQuery({
    queryKey: ["assets", "heads"],
    queryFn: listAssetHeads,
    enabled: Boolean(target),
  });

  const submit = useMutation({
    mutationFn: () =>
      submitAssetReturn(target!.id, { head_id: headId, condition_note: note.trim(), photos }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets", "my"] });
      setTarget(null);
      setHeadId("");
      setNote("");
      setPhotos([]);
      setError(null);
    },
    onError: (err: unknown) => setError(parseApiError(err).message),
  });

  const pending = new Set(
    (returns.data ?? []).filter((r) => r.status === "submitted").map((r) => r.assignment_id)
  );
  const open = (mine.data ?? []).filter((a) => !a.returned_on);

  const columns: DataTableColumn<AssetAssignmentItem>[] = [
    { key: "asset_code", header: "Code", render: (a) => <span className="font-mono text-xs">{a.asset_code}</span> },
    // The register's column keys, so a view saved on the "assets" list means the same here.
    { key: "name", header: "Asset", render: (a) => a.asset_name },
    { key: "category", header: "Category", render: (a) => a.asset_category },
    { key: "assigned_on", header: "Assigned on", render: (a) => a.assigned_on },
    {
      key: "return",
      header: "Return",
      render: (a) =>
        pending.has(a.id) ? (
          <span className="text-text-muted">Return submitted</span>
        ) : (
          <Button size="sm" variant="secondary" onClick={() => setTarget(a)}>
            Return
          </Button>
        ),
    },
  ];
  const list = useListView({ entity: "my_assets", columns, rows: open, rowKey: (a: AssetAssignmentItem) => a.id });

  return (
    <PageShell>
      <ErrorLine error={error} />
      <Card>
        <ListHeader list={list} />
        {open.length === 0 ? (
          <EmptyState title="No assets with you" description="Assets the company gives you appear here." />
        ) : (
          <DataTable<AssetAssignmentItem>
            columns={list.columns}
            rows={list.rows}
            rowKey={(a) => a.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>
      {(returns.data ?? []).length > 0 && (
        <Card>
          <h2 className="text-base font-semibold mb-3">My returns</h2>
          <ul className="divide-y divide-border">
            {(returns.data ?? []).map((r) => (
              <li key={r.id} className="py-2 text-sm flex justify-between gap-4">
                <span>
                  {r.asset_code} {r.asset_name}
                </span>
                <span>
                  {STATUS_LABEL[r.status]}
                  {r.response_reason ? `: ${r.response_reason}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Drawer open={Boolean(target)} onClose={() => setTarget(null)} title={`Return ${target?.asset_name ?? ""}`}>
        <div className="flex flex-col gap-3">
          <FormRow label="Hand it to" htmlFor="return-head" required>
            <Select id="return-head" value={headId} onChange={(e) => setHeadId(e.target.value)}>
              <option value="">Choose a department head…</option>
              {(heads.data ?? []).map((h) => (
                <option key={h.employee_id} value={h.employee_id}>
                  {h.name} — {h.department_name}
                </option>
              ))}
            </Select>
          </FormRow>
          <FormRow label="Condition" htmlFor="return-note">
            <textarea
              id="return-note"
              value={note}
              maxLength={2000}
              onChange={(e) => setNote(e.target.value)}
              className={INPUT}
            />
          </FormRow>
          <FormRow label="Photos" htmlFor="return-photos" helpText="JPG or PNG.">
            <input
              id="return-photos"
              type="file"
              multiple
              accept={PHOTO_TYPES}
              onChange={(e) => setPhotos(Array.from(e.target.files ?? []))}
            />
          </FormRow>
          <Button variant="primary" disabled={!headId || submit.isPending} onClick={() => submit.mutate()}>
            Submit return
          </Button>
        </div>
      </Drawer>
    </PageShell>
  );
}

// --- Approvals (the head's inbox) ---------------------------------------------------

export function AssetApprovalsPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<AssetReturn["status"]>("submitted");
  const [target, setTarget] = useState<AssetReturn | null>(null);
  const [decision, setDecision] = useState<"approve" | "reject">("approve");
  const [reason, setReason] = useState("");
  const [damaged, setDamaged] = useState(false);
  const [level, setLevel] = useState<DefectLevel>("minor");
  const [detail, setDetail] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);

  const inbox = useQuery({
    queryKey: ["assets", "inbox", status],
    queryFn: () => listAssetReturnInbox(status),
  });

  const reset = () => {
    setTarget(null);
    setDecision("approve");
    setReason("");
    setDamaged(false);
    setDetail("");
    setPhotos([]);
  };

  const respond = useMutation({
    mutationFn: () =>
      respondToAssetReturn(target!.id, {
        decision,
        reason: reason.trim() || undefined,
        ...(decision === "approve" && damaged
          ? { defect_level: level, damage_detail: detail.trim(), damage_photos: photos }
          : { photos }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets", "inbox"] });
      reset();
      setError(null);
    },
    onError: (err: unknown) => setError(parseApiError(err).message),
  });

  const ready =
    decision === "reject" ? reason.trim().length > 0 : !damaged || detail.trim().length > 0;

  const columns: DataTableColumn<AssetReturn>[] = [
    { key: "asset", header: "Asset", render: (r) => `${r.asset_code ?? ""} ${r.asset_name ?? ""}` },
    { key: "by", header: "Returned by", render: (r) => r.submitted_by_name },
    { key: "note", header: "Condition", render: (r) => r.condition_note ?? "—" },
    { key: "photos", header: "Photos", render: (r) => r.photos.length },
    {
      key: "act",
      header: "",
      render: (r) =>
        r.status === "submitted" ? (
          <Button size="sm" variant="primary" onClick={() => setTarget(r)}>
            Review
          </Button>
        ) : (
          STATUS_LABEL[r.status]
        ),
    },
  ];
  const list = useListView({ entity: "asset_requests", columns, rows: inbox.data, rowKey: (r: AssetReturn) => r.id });

  return (
    <PageShell>
      <ErrorLine error={error} />
      <Card>
        <div className="mb-3">
          <Select
            aria-label="Return status"
            value={status}
            onChange={(e) => setStatus(e.target.value as AssetReturn["status"])}
            className="w-56"
          >
            <option value="submitted">Waiting for me</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </Select>
        </div>
        <ListHeader list={list} />
        {(inbox.data ?? []).length === 0 ? (
          <EmptyState title="Nothing here" description="Returns handed to you appear here." />
        ) : (
          <DataTable<AssetReturn>
            columns={list.columns}
            rows={list.rows}
            rowKey={(r) => r.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>

      <Drawer open={Boolean(target)} onClose={reset} title={`Return of ${target?.asset_name ?? ""}`}>
        <div className="flex flex-col gap-3">
          <FormRow label="Decision" htmlFor="return-decision">
            <Select
              id="return-decision"
              value={decision}
              onChange={(e) => setDecision(e.target.value as "approve" | "reject")}
            >
              <option value="approve">Accept the asset</option>
              <option value="reject">Send it back</option>
            </Select>
          </FormRow>
          {decision === "approve" && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={damaged} onChange={(e) => setDamaged(e.target.checked)} />
              The asset is damaged
            </label>
          )}
          {decision === "approve" && damaged && (
            <>
              <FormRow label="Defect level" htmlFor="damage-level" required>
                <Select id="damage-level" value={level} onChange={(e) => setLevel(e.target.value as DefectLevel)}>
                  {(Object.keys(DEFECT_LABEL) as DefectLevel[]).map((k) => (
                    <option key={k} value={k}>
                      {DEFECT_LABEL[k]}
                    </option>
                  ))}
                </Select>
              </FormRow>
              <FormRow label="What is damaged" htmlFor="damage-detail" required>
                <textarea
                  id="damage-detail"
                  value={detail}
                  maxLength={4000}
                  onChange={(e) => setDetail(e.target.value)}
                  className={INPUT}
                />
              </FormRow>
            </>
          )}
          <FormRow
            label={decision === "reject" ? "Reason" : "Note"}
            htmlFor="return-reason"
            required={decision === "reject"}
          >
            <textarea
              id="return-reason"
              value={reason}
              maxLength={2000}
              onChange={(e) => setReason(e.target.value)}
              className={INPUT}
            />
          </FormRow>
          <FormRow label="Photos" htmlFor="respond-photos" helpText="JPG or PNG.">
            <input
              id="respond-photos"
              type="file"
              multiple
              accept={PHOTO_TYPES}
              onChange={(e) => setPhotos(Array.from(e.target.files ?? []))}
            />
          </FormRow>
          <Button variant="primary" disabled={!ready || respond.isPending} onClick={() => respond.mutate()}>
            {decision === "reject" ? "Send back" : damaged ? "Accept and report damage" : "Accept"}
          </Button>
        </div>
      </Drawer>
    </PageShell>
  );
}

// --- Categories ---------------------------------------------------------------------

interface CategoryDraft {
  id: string | null;
  name: string;
  code: string;
  rate: string;
  life: string;
  active: boolean;
}

const EMPTY_DRAFT: CategoryDraft = { id: null, name: "", code: "", rate: "", life: "", active: true };

export function AssetCategoriesPage() {
  const qc = useQueryClient();
  const canEdit = useCan("hr.employees", "operate", "company");
  const [draft, setDraft] = useState<CategoryDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cats = useQuery({ queryKey: ["asset-categories"], queryFn: listAssetCategories });

  const save = useMutation({
    mutationFn: () => {
      const d = draft!;
      const body = {
        name: d.name.trim(),
        code: d.code.trim(),
        depreciation_rate_percent: d.rate.trim() || null,
        useful_life_months: d.life.trim() ? Number(d.life) : null,
        is_active: d.active,
      };
      return d.id ? updateAssetCategory(d.id, body) : createAssetCategory(body);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["asset-categories"] });
      qc.invalidateQueries({ queryKey: ["assets"] });
      setDraft(null);
      setError(null);
    },
    onError: (err: unknown) => setError(parseApiError(err).message),
  });

  const edit = (c: AssetCategory) =>
    setDraft({
      id: c.id,
      name: c.name,
      code: c.code,
      rate: c.depreciation_rate_percent ?? "",
      life: c.useful_life_months != null ? String(c.useful_life_months) : "",
      active: c.is_active,
    });

  const columns: DataTableColumn<AssetCategory>[] = [
    { key: "name", header: "Name", render: (c) => c.name },
    { key: "code", header: "Code", render: (c) => <span className="font-mono text-xs">{c.code}</span> },
    {
      key: "rate",
      header: "Depreciation a year",
      render: (c) => (c.depreciation_rate_percent != null ? `${c.depreciation_rate_percent}%` : "Not set"),
    },
    { key: "life", header: "Useful life (months)", render: (c) => c.useful_life_months ?? "—" },
    { key: "count", header: "Assets", render: (c) => c.asset_count },
    { key: "active", header: "Active", render: (c) => (c.is_active ? "Yes" : "No") },
  ];
  if (canEdit) {
    columns.push({
      key: "edit",
      header: "",
      render: (c) => (
        <Button size="sm" variant="secondary" onClick={() => edit(c)}>
          Edit
        </Button>
      ),
    });
  }

  const list = useListView({ entity: "asset_categories", columns, rows: cats.data, rowKey: (c: AssetCategory) => c.id });

  const set = (patch: Partial<CategoryDraft>) => setDraft((d) => (d ? { ...d, ...patch } : d));

  return (
    <PageShell>
      <ErrorLine error={error} />
      {canEdit && (
        <div className="flex justify-end">
          <Button variant="primary" onClick={() => setDraft(EMPTY_DRAFT)}>
            Add category
          </Button>
        </div>
      )}
      <Card>
        <ListHeader list={list} />
        {(cats.data ?? []).length === 0 ? (
          <EmptyState title="No categories yet" description="Every asset belongs to a category." />
        ) : (
          <DataTable<AssetCategory>
            columns={list.columns}
            rows={list.rows}
            rowKey={(c) => c.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>
      {canEdit && (
        <Drawer
          open={Boolean(draft)}
          onClose={() => setDraft(null)}
          title={draft?.id ? "Edit category" : "Add category"}
        >
          {draft && (
            <div className="flex flex-col gap-3">
              <FormRow label="Name" htmlFor="cat-name" required>
                <input id="cat-name" value={draft.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} className={INPUT} />
              </FormRow>
              <FormRow label="Code" htmlFor="cat-code" required helpText="Letters, digits, - and _.">
                <input id="cat-code" value={draft.code} maxLength={30} onChange={(e) => set({ code: e.target.value })} className={INPUT} />
              </FormRow>
              {/* Package 25 (finding 9): one depreciation basis. The value, and the recovery
                  proposed for damage, are worked out from whichever is filled in. */}
              <FormRow
                label="Depreciation % a year"
                htmlFor="cat-rate"
                helpText={draft.life.trim() ? "A useful life is set; clear it to use a yearly rate." : "Or give a useful life below, not both. With neither, assets keep their purchase value."}
              >
                <input id="cat-rate" inputMode="decimal" value={draft.rate} disabled={Boolean(draft.life.trim())} onChange={(e) => set({ rate: e.target.value })} className={INPUT} />
              </FormRow>
              <FormRow
                label="Useful life (months)"
                htmlFor="cat-life"
                helpText={draft.rate.trim() ? "A yearly rate is set; clear it to use a useful life." : "Worth nothing after this many months, losing the same amount each month."}
              >
                <input id="cat-life" inputMode="numeric" value={draft.life} disabled={Boolean(draft.rate.trim())} onChange={(e) => set({ life: e.target.value })} className={INPUT} />
              </FormRow>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={draft.active} onChange={(e) => set({ active: e.target.checked })} />
                Active
              </label>
              <Button
                variant="primary"
                disabled={!draft.name.trim() || !draft.code.trim() || save.isPending}
                onClick={() => save.mutate()}
              >
                Save category
              </Button>
            </div>
          )}
        </Drawer>
      )}
    </PageShell>
  );
}

// --- Damage decisions ---------------------------------------------------------------

export function AssetDamagePage() {
  const qc = useQueryClient();
  const { money } = useMoney();
  const canCharge = useCan("hr.asset_damage_recovery", "operate", "company");
  const canWaive = useCan("hr.asset_waive", "operate", "company");
  const [openOnly, setOpenOnly] = useState(true);
  const [target, setTarget] = useState<AssetDamageCase | null>(null);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  const cases = useQuery({
    queryKey: ["assets", "damages", openOnly],
    queryFn: () => listAssetDamages(openOnly),
  });

  const done = () => {
    qc.invalidateQueries({ queryKey: ["assets", "damages"] });
    setTarget(null);
    setAmount("");
    setReason("");
    setError(null);
  };
  const onError = (err: unknown) => setError(parseApiError(err).message);

  // The server decides how a recovery is taken: in the F&F for a leaver, from salary otherwise.
  const charge = useMutation({
    mutationFn: () =>
      chargeAssetDamage(target!.damage.id, {
        amount: amount.trim() || undefined,
        reason: reason.trim() || undefined,
        recovery_mode: target!.leaving ? "fnf" : "salary_deduction",
      }),
    onSuccess: done,
    onError,
  });
  const waive = useMutation({
    mutationFn: () => waiveAssetDamage(target!.damage.id, reason.trim()),
    onSuccess: done,
    onError,
  });

  const columns: DataTableColumn<AssetDamageCase>[] = [
    { key: "asset", header: "Asset", render: (c) => `${c.asset_code} ${c.asset_name}` },
    { key: "employee", header: "Employee", render: (c) => c.employee_name + (c.leaving ? " (leaving)" : "") },
    { key: "level", header: "Defect", render: (c) => DEFECT_LABEL[c.damage.defect_level] },
    { key: "value", header: "Current value", render: (c) => money(c.damage.assessed_value) },
    { key: "proposed", header: "Proposed recovery", render: (c) => money(c.damage.proposed_recovery) },
    {
      key: "decision",
      header: "Decision",
      render: (c) =>
        c.damage.recovery_mode ? (
          c.damage.recovery_mode === "waived" ? (
            "Waived"
          ) : (
            `${money(c.damage.final_recovery)} — ${c.damage.recovery_mode === "fnf" ? "F&F" : "salary"}`
          )
        ) : canCharge || canWaive ? (
          <Button size="sm" variant="primary" onClick={() => setTarget(c)}>
            Decide
          </Button>
        ) : (
          "Open"
        ),
    },
  ];

  const list = useListView({ entity: "asset_damage", columns, rows: cases.data, rowKey: (c: AssetDamageCase) => c.damage.id });

  const overriding = amount.trim().length > 0;

  return (
    <PageShell>
      <ErrorLine error={error} />
      <Card>
        <label className="flex items-center gap-2 text-sm mb-3">
          <input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />
          Undecided only
        </label>
        <ListHeader list={list} />
        {(cases.data ?? []).length === 0 ? (
          <EmptyState title="No damage cases" description="Damage a head reports on a return appears here." />
        ) : (
          <DataTable<AssetDamageCase>
            columns={list.columns}
            rows={list.rows}
            rowKey={(c) => c.damage.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>

      <Drawer open={Boolean(target)} onClose={() => setTarget(null)} title={`Damage to ${target?.asset_name ?? ""}`}>
        {target && (
          <div className="flex flex-col gap-3 text-sm">
            <p>{target.damage.detail}</p>
            <dl className="grid grid-cols-2 gap-y-1">
              <dt className="text-text-muted">Purchase amount</dt>
              <dd>{money(target.valuation.purchase_amount)}</dd>
              <dt className="text-text-muted">Current value</dt>
              <dd>{money(target.damage.assessed_value)}</dd>
              <dt className="text-text-muted">Proposed recovery</dt>
              <dd>{money(target.damage.proposed_recovery)}</dd>
              <dt className="text-text-muted">Taken through</dt>
              <dd>{target.leaving ? "Full and final settlement" : "Next salary"}</dd>
            </dl>
            <div>
              <h3 className="font-medium mb-1">Who has held it</h3>
              <ul>
                {target.handlers.map((h) => (
                  <li key={`${h.employee_id}-${h.assigned_on}`}>
                    {h.name}: {h.assigned_on} to {h.returned_on ?? "now"}
                  </li>
                ))}
              </ul>
            </div>
            {canCharge && (
              <FormRow label="Different amount" htmlFor="damage-amount" helpText="Leave empty to recover the proposed amount.">
                <input id="damage-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} className={INPUT} />
              </FormRow>
            )}
            <FormRow label="Reason" htmlFor="damage-reason" required={overriding}>
              <textarea id="damage-reason" value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} className={INPUT} />
            </FormRow>
            <div className="flex gap-2">
              {canCharge && (
                <Button
                  variant="primary"
                  disabled={(overriding && !reason.trim()) || charge.isPending}
                  onClick={() => charge.mutate()}
                >
                  Recover
                </Button>
              )}
              {canWaive && (
                <Button variant="secondary" disabled={!reason.trim() || waive.isPending} onClick={() => waive.mutate()}>
                  Waive
                </Button>
              )}
            </div>
          </div>
        )}
      </Drawer>
    </PageShell>
  );
}

// --- Depreciation -------------------------------------------------------------------

export function AssetDepreciationPage() {
  const { money } = useMoney();
  const assets = useQuery({ queryKey: ["assets", "depreciation"], queryFn: () => listAssetsWithValue() });

  const columns: DataTableColumn<AssetWithValue>[] = [
    { key: "asset", header: "Asset", render: (a) => `${a.asset_code} ${a.name}` },
    { key: "category", header: "Category", render: (a) => a.category_name ?? a.category },
    { key: "purchase_date", header: "Bought", render: (a) => a.purchase_date ?? "—" },
    { key: "purchase_amount", header: "Purchase amount", render: (a) => (a.purchase_amount != null ? money(a.purchase_amount) : "—") },
    {
      key: "rate",
      header: "Depreciation",
      render: (a) =>
        a.valuation?.useful_life_months
          ? `Over ${a.valuation.useful_life_months} months`
          : a.valuation?.rate_set
            ? `${a.valuation.depreciation_rate_percent}% a year`
            : "Not set",
    },
    { key: "months", header: "Months held", render: (a) => a.valuation?.months_elapsed ?? "—" },
    {
      key: "value",
      header: "Current value",
      render: (a) => (a.valuation?.current_value != null ? money(a.valuation.current_value) : "—"),
    },
  ];
  const list = useListView({ entity: "asset_depreciation", columns, rows: assets.data, rowKey: (a: AssetWithValue) => a.id });

  return (
    <PageShell>
      <Card>
        <ListHeader list={list} />
        {(assets.data ?? []).length === 0 ? (
          <EmptyState title="No assets" description="Assets with a purchase amount and a category rate show their value here." />
        ) : (
          <DataTable<AssetWithValue>
            columns={list.columns}
            rows={list.rows}
            rowKey={(a) => a.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>
    </PageShell>
  );
}
