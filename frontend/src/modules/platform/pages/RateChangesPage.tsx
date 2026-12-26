import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { Drawer } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { DateInput } from "../../../shared/components/DateInput";
import { formatDate, todayIso } from "../../../shared/utils/date";
import {
  approveRateDraft,
  createRateSource,
  getRateDraft,
  listRateDrafts,
  listRateSources,
  rejectRateDraft,
  updateRateDraft,
  updateRateSource,
  verifyRateDraft,
  type RateDraftDetail,
  type RateDraftKind,
  type RateDraftListItem,
  type RateDraftStatus,
  type RateSchemeGroup,
  type RateSource,
} from "../api";

/**
 * Statutory rate changes (super admin; package 25 phase 3, SCREEN_GAPS platform Table 1).
 *
 * The daily rate check opens a draft when an official page changes. A draft goes
 * pending -> verified -> approved (or rejected), and only approving changes a live PF, ESI,
 * PT or income-tax row, through the same code as the direct write routes. Verifying asks for
 * the official links checked; approving asks for a confirmation. The server validates the
 * numbers with the same schemas as those routes and refuses each step out of order (409).
 */

const KIND_LABEL: Record<RateDraftKind, string> = {
  statutory_rate: "PF / ESI rate",
  pt_slabs: "Professional tax slabs",
  tax_slabs: "Income-tax slabs",
  no_numbers: "Numbers not filled in yet",
};

const STATUS_LABEL: Record<RateDraftStatus, string> = {
  pending: "Waiting for verification",
  verified: "Verified, waiting for approval",
  approved: "Approved (live)",
  rejected: "Rejected",
};

const GROUP_LABEL: Record<RateSchemeGroup, string> = {
  epf_esi: "PF and ESI",
  professional_tax: "Professional tax",
  income_tax: "Income tax",
  social_security: "Social security",
  other: "Other",
};

const INPUT = "border border-slate-300 rounded-md px-2 py-1 text-sm";

function place(country: string, state: string | null): string {
  return state ? `${country} · ${state}` : country;
}

export function RateChangesPage() {
  const [tab, setTab] = useState<"drafts" | "sources">("drafts");
  return (
    <div className="container">
      <h1 className="text-xl font-semibold mb-1">Statutory rate changes</h1>
      <p className="text-sm text-slate-500 mb-4">
        A changed official page opens a draft. Only an approved draft changes a live rate.
      </p>
      <div role="tablist" aria-label="Rate changes" className="flex gap-4 border-b border-slate-200 mb-4">
        {(["drafts", "sources"] as const).map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={`pb-2 text-sm ${tab === t ? "border-b-2 border-indigo-600 font-semibold" : "text-slate-500"}`}
          >
            {t === "drafts" ? "Drafts" : "Official sources"}
          </button>
        ))}
      </div>
      {tab === "drafts" ? <DraftsTab /> : <SourcesTab />}
    </div>
  );
}

// ── Drafts ───────────────────────────────────────────────────────────────────

function DraftsTab() {
  const [status, setStatus] = useState<RateDraftStatus>("pending");
  const [rows, setRows] = useState<RateDraftListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  async function reload() {
    setRows((await listRateDrafts(status)).items);
  }

  useEffect(() => {
    setRows(null);
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  return (
    <section>
      <label className="text-sm">
        Show{" "}
        <select className={INPUT} value={status} onChange={(e) => setStatus(e.target.value as RateDraftStatus)}>
          {(Object.keys(STATUS_LABEL) as RateDraftStatus[]).map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {rows !== null && rows.length === 0 && <p className="mt-4 text-sm text-slate-500">No drafts here.</p>}
      {rows !== null && rows.length > 0 && (
        <table className="mt-4 w-full text-sm" aria-label="Rate drafts">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1">Where</th>
              <th>What</th>
              <th>Why</th>
              <th>Opened</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((d) => (
              <tr key={d.id} className="border-t border-slate-100">
                <td className="py-1">{place(d.country, d.state)}</td>
                <td>{KIND_LABEL[d.kind]}</td>
                <td>{d.reason}</td>
                <td>{formatDate(d.created_at)}</td>
                <td className="text-right">
                  <button type="button" className="underline" onClick={() => setOpen(d.id)}>
                    Open
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {open && (
        <DraftDrawer
          id={open}
          onClose={() => setOpen(null)}
          onChanged={() => void reload().catch((err: unknown) => setError(parseApiError(err).message))}
        />
      )}
    </section>
  );
}

function DraftDrawer({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const [draft, setDraft] = useState<RateDraftDetail | null>(null);
  const [kind, setKind] = useState<RateDraftKind>("no_numbers");
  const [numbers, setNumbers] = useState("");
  const [links, setLinks] = useState("");
  const [note, setNote] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  function show(d: RateDraftDetail) {
    setDraft(d);
    setKind(d.kind);
    setNumbers(d.proposed ? JSON.stringify(d.proposed, null, 2) : "");
  }

  useEffect(() => {
    getRateDraft(id)
      .then(show)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, [id]);

  async function run(step: () => Promise<RateDraftDetail>, done: string) {
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      show(await step());
      setStatus(done);
      onChanged();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  }

  function saveNumbers() {
    let proposed: Record<string, unknown> | null = null;
    if (kind !== "no_numbers") {
      try {
        const parsed: unknown = JSON.parse(numbers || "{}");
        if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("not an object");
        proposed = parsed as Record<string, unknown>;
      } catch {
        setError("The numbers must be a JSON object, as the direct rate forms send.");
        return;
      }
    }
    void run(() => updateRateDraft(id, { kind, proposed }), "Numbers saved.");
  }

  function verify() {
    const urls = links
      .split(/\s+/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (urls.length === 0) {
      setError("List at least one official link you checked.");
      return;
    }
    void run(() => verifyRateDraft(id, urls), "Verified. Another look, then approve.");
  }

  function reject() {
    if (!note.trim()) {
      setError("Say why the draft is rejected.");
      return;
    }
    void run(() => rejectRateDraft(id, note.trim()), "Rejected.");
  }

  const open = draft !== null && (draft.status === "pending" || draft.status === "verified");

  return (
    <Drawer open onClose={onClose} title={draft ? `${place(draft.country, draft.state)}: ${KIND_LABEL[draft.kind]}` : "Rate draft"}>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {status && (
        <p role="status" className="mb-3 text-sm text-slate-700">
          {status}
        </p>
      )}
      {draft === null ? (
        !error && <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <div className="flex flex-col gap-4 text-sm">
          <p>
            <strong>{STATUS_LABEL[draft.status]}</strong>. {draft.reason}
          </p>
          {draft.sources.length > 0 && (
            <div>
              <h3 className="font-semibold">Pages that changed</h3>
              <ul>
                {draft.sources.map((s) => (
                  <li key={s.url}>
                    <a href={s.url} target="_blank" rel="noreferrer" className="underline">
                      {s.title || s.url}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div>
            <h3 className="font-semibold">In force today</h3>
            <pre aria-label="Rates in force today" className="bg-slate-50 p-2 rounded text-xs overflow-auto max-h-48">
              {JSON.stringify(draft.current, null, 2)}
            </pre>
          </div>

          {draft.status === "pending" ? (
            <div className="flex flex-col gap-2">
              <h3 className="font-semibold">Proposed numbers</h3>
              <label>
                What changes{" "}
                <select className={INPUT} value={kind} onChange={(e) => setKind(e.target.value as RateDraftKind)}>
                  {(Object.keys(KIND_LABEL) as RateDraftKind[]).map((k) => (
                    <option key={k} value={k}>
                      {KIND_LABEL[k]}
                    </option>
                  ))}
                </select>
              </label>
              {kind !== "no_numbers" && (
                <textarea
                  aria-label="Proposed numbers"
                  className={`${INPUT} font-mono text-xs h-40`}
                  value={numbers}
                  onChange={(e) => setNumbers(e.target.value)}
                />
              )}
              <button type="button" className="self-start underline" disabled={busy} onClick={saveNumbers}>
                Save numbers
              </button>
            </div>
          ) : (
            draft.proposed && (
              <div>
                <h3 className="font-semibold">Proposed numbers</h3>
                <pre className="bg-slate-50 p-2 rounded text-xs overflow-auto max-h-48">
                  {JSON.stringify(draft.proposed, null, 2)}
                </pre>
              </div>
            )
          )}

          {draft.status === "pending" && (
            <div className="flex flex-col gap-2">
              <h3 className="font-semibold">Verify</h3>
              <label>
                Official links you checked (one per line)
                <textarea className={`${INPUT} w-full h-20`} value={links} onChange={(e) => setLinks(e.target.value)} />
              </label>
              <button
                type="button"
                className="self-start px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
                disabled={busy}
                onClick={verify}
              >
                Verify
              </button>
            </div>
          )}

          {draft.status === "verified" && (
            <div>
              <p className="text-slate-600">
                Checked against: {(draft.sources_checked ?? []).join(", ")}
                {draft.verified_at && ` on ${formatDate(draft.verified_at)}`}
              </p>
              <button
                type="button"
                className="mt-2 px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
                disabled={busy}
                onClick={() => setConfirm(true)}
              >
                Approve
              </button>
            </div>
          )}

          {open && (
            <div className="flex flex-col gap-2 border-t border-slate-100 pt-3">
              <label>
                Why reject
                <input className={`${INPUT} w-full`} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <button type="button" className="self-start underline text-red-700" disabled={busy} onClick={reject}>
                Reject
              </button>
            </div>
          )}

          {draft.status === "approved" && draft.approved_at && <p>Approved on {formatDate(draft.approved_at)}.</p>}
          {draft.status === "rejected" && draft.decision_note && <p>Rejected: {draft.decision_note}</p>}
        </div>
      )}
      <ConfirmDialog
        open={confirm}
        title="Approve this rate change"
        message={
          draft
            ? `This changes the live ${KIND_LABEL[draft.kind]} for ${place(draft.country, draft.state)}. Payroll runs use it from its effective date.`
            : ""
        }
        confirmLabel="Approve"
        busy={busy}
        onConfirm={() => void run(() => approveRateDraft(id), "Approved. The new rate is live.")}
        onCancel={() => setConfirm(false)}
      />
    </Drawer>
  );
}

// ── Official sources ─────────────────────────────────────────────────────────

const EMPTY_SOURCE = {
  country: "IN",
  state: "",
  scheme_group: "epf_esi" as RateSchemeGroup,
  title: "",
  source_url: "",
  interval_months: 1,
  next_check_on: todayIso(),
};

function SourcesTab() {
  const [rows, setRows] = useState<RateSource[] | null>(null);
  const [form, setForm] = useState(EMPTY_SOURCE);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function reload() {
    setRows((await listRateSources()).items);
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function act(step: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await step();
      await reload();
      return true;
    } catch (err: unknown) {
      setError(parseApiError(err).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function add() {
    const ok = await act(() =>
      createRateSource({ ...form, state: form.state.trim() || null, title: form.title.trim(), source_url: form.source_url.trim() }),
    );
    if (ok) setForm(EMPTY_SOURCE);
  }

  return (
    <section>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {rows !== null && rows.length === 0 && <p className="text-sm text-slate-500">No official sources yet.</p>}
      {rows !== null && rows.length > 0 && (
        <table className="w-full text-sm" aria-label="Official sources">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1">Source</th>
              <th>Where</th>
              <th>Scheme</th>
              <th>Checked every</th>
              <th>Next check</th>
              <th>Last result</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} className={`border-t border-slate-100 ${s.active ? "" : "text-slate-400"}`}>
                <td className="py-1">
                  <a href={s.source_url} target="_blank" rel="noreferrer" className="underline">
                    {s.title}
                  </a>
                </td>
                <td>{place(s.country, s.state)}</td>
                <td>{GROUP_LABEL[s.scheme_group]}</td>
                <td>{s.interval_months} month(s)</td>
                <td>{formatDate(s.next_check_on)}</td>
                <td>{s.last_result}</td>
                <td className="text-right">
                  <button
                    type="button"
                    className="underline"
                    disabled={busy}
                    onClick={() => void act(() => updateRateSource(s.id, { active: !s.active }))}
                  >
                    {s.active ? `Pause ${s.title}` : `Resume ${s.title}`}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h2 className="text-base font-semibold mt-6 mb-2">Add an official source</h2>
      <div className="flex flex-wrap gap-3 items-end text-sm">
        <label className="flex flex-col">
          Title
          <input className={INPUT} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        </label>
        <label className="flex flex-col">
          Official link
          <input className={INPUT} value={form.source_url} onChange={(e) => setForm({ ...form, source_url: e.target.value })} />
        </label>
        <label className="flex flex-col">
          Country
          <input className={`${INPUT} w-16`} value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} />
        </label>
        <label className="flex flex-col">
          State (optional)
          <input className={`${INPUT} w-20`} value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })} />
        </label>
        <label className="flex flex-col">
          Scheme
          <select
            className={INPUT}
            value={form.scheme_group}
            onChange={(e) => setForm({ ...form, scheme_group: e.target.value as RateSchemeGroup })}
          >
            {(Object.keys(GROUP_LABEL) as RateSchemeGroup[]).map((g) => (
              <option key={g} value={g}>
                {GROUP_LABEL[g]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col">
          Every (months)
          <input
            type="number"
            min={1}
            max={24}
            className={`${INPUT} w-20`}
            value={form.interval_months}
            onChange={(e) => setForm({ ...form, interval_months: Number(e.target.value) || 1 })}
          />
        </label>
        <label className="flex flex-col">
          First check
          <DateInput className={INPUT} value={form.next_check_on} onChange={(e) => setForm({ ...form, next_check_on: e.target.value })} />
        </label>
        <button
          type="button"
          disabled={busy || !form.title.trim() || !form.source_url.trim()}
          onClick={() => void add()}
          className="px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
        >
          Add source
        </button>
      </div>
    </section>
  );
}
