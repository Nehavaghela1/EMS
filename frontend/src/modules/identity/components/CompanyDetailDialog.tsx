import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { listSupportedRegions } from "../../payroll/api";
import {
  deactivateCompanyByAdmin,
  getCompanyDetail,
  reactivateCompanyByAdmin,
  updateCompanyByAdmin,
  type AdminCompanyUpdateInput,
  type CompanyDetailResponse,
} from "../api";

interface Props {
  companyId: string;
  onClose: () => void;
  /** Called after anything was saved, so the lists behind the dialog refresh. */
  onChanged: () => void | Promise<void>;
}

type ProfileField = "name" | "industry" | "phone" | "website" | "address" | "city" | "state" | "pincode";

const PROFILE_FIELDS: { key: ProfileField; label: string; required?: boolean }[] = [
  { key: "name", label: "Company name", required: true },
  { key: "industry", label: "Industry" },
  { key: "phone", label: "Phone" },
  { key: "website", label: "Website" },
  { key: "address", label: "Address" },
  { key: "city", label: "City" },
  { key: "state", label: "State" },
  { key: "pincode", label: "Pincode" },
];

function profileForm(detail: CompanyDetailResponse): Record<ProfileField, string> {
  return {
    name: detail.name ?? "",
    industry: detail.industry ?? "",
    phone: detail.phone ?? "",
    website: detail.website ?? "",
    address: detail.address ?? "",
    city: detail.city ?? "",
    state: detail.state ?? "",
    pincode: detail.pincode ?? "",
  };
}

/**
 * The super admin's one company screen (package 25 phase 3, finding 28): details, the
 * corrections only the platform may make (country, PAN, GSTIN) and closing or reopening
 * the company. The status is never a dropdown: approve and reject live on the pending
 * list, and closing goes through Deactivate, which every request checks.
 *
 * PAN and GSTIN arrive masked. They become editable only after "Show", which the server
 * audits, so a masked value is never sent back as if it were the real one.
 */
export function CompanyDetailDialog({ companyId, onClose, onChanged }: Props) {
  const [detail, setDetail] = useState<CompanyDetailResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [revealed, setRevealed] = useState<{ pan: string; gst: string } | null>(null);
  const [form, setForm] = useState<Record<ProfileField, string> | null>(null);
  const [country, setCountry] = useState("");
  const [pan, setPan] = useState("");
  const [gst, setGst] = useState("");
  const [closing, setClosing] = useState(false);
  const [reason, setReason] = useState("");
  const firstFieldRef = useRef<HTMLInputElement>(null);

  const regions = useQuery({ queryKey: ["regions"], queryFn: listSupportedRegions, enabled: editing });

  useEffect(() => {
    let live = true;
    getCompanyDetail(companyId)
      .then((d) => {
        if (live) setDetail(d);
      })
      .catch((err) => {
        if (live) setLoadError(parseApiError(err).message);
      });
    return () => {
      live = false;
    };
  }, [companyId]);

  useEffect(() => {
    if (editing) firstFieldRef.current?.focus();
  }, [editing]);

  async function reveal() {
    setError(null);
    setBusy(true);
    try {
      const full = await getCompanyDetail(companyId, true);
      setRevealed({ pan: full.pan_number ?? "", gst: full.gst_number ?? "" });
      setPan(full.pan_number ?? "");
      setGst(full.gst_number ?? "");
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  function startEdit() {
    if (!detail) return;
    setForm(profileForm(detail));
    setCountry(detail.country);
    setError(null);
    setNotice(null);
    setEditing(true);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!detail || !form) return;
    const input: AdminCompanyUpdateInput = {};
    for (const { key } of PROFILE_FIELDS) {
      if (form[key].trim() !== (detail[key] ?? "")) input[key] = form[key].trim();
    }
    if (country && country !== detail.country) input.country = country;
    if (revealed) {
      if (pan.trim().toUpperCase() !== revealed.pan) input.pan_number = pan.trim().toUpperCase();
      if (gst.trim().toUpperCase() !== revealed.gst) input.gst_number = gst.trim().toUpperCase();
    }
    if (Object.keys(input).length === 0) {
      setEditing(false);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await updateCompanyByAdmin(companyId, input);
      const fresh = await getCompanyDetail(companyId);
      setDetail(fresh);
      setRevealed(null);
      setEditing(false);
      setNotice("Company details saved.");
      await onChanged();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function deactivate() {
    if (!reason.trim()) {
      setError("Give a reason. It is kept with the company record.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await deactivateCompanyByAdmin(companyId, reason.trim());
      setDetail(await getCompanyDetail(companyId));
      setClosing(false);
      setReason("");
      setNotice("Company deactivated. Its users are signed out on their next request.");
      await onChanged();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function reactivate() {
    setBusy(true);
    setError(null);
    try {
      await reactivateCompanyByAdmin(companyId);
      setDetail(await getCompanyDetail(companyId));
      setNotice("Company reactivated. Its users can sign in again.");
      await onChanged();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const inactive = detail?.is_active === false;

  return (
    <div className="modal-backdrop" onClick={() => !busy && onClose()}>
      <div
        className="modal stack"
        role="dialog"
        aria-modal="true"
        aria-labelledby="company-dialog-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <h3 id="company-dialog-title">{detail?.name ?? "Company"}</h3>
          {detail && (
            <span className={inactive ? "badge badge-danger" : "badge badge-muted"}>
              {inactive ? "Deactivated" : detail.status}
            </span>
          )}
          <button type="button" className="modal-close-btn" onClick={onClose} disabled={busy} title="Close">
            ✕
          </button>
        </div>

        <div className="modal-body stack">
          {loadError && <div className="alert alert-error">{loadError}</div>}
          {!detail && !loadError && <p className="text-muted">Loading company…</p>}
          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          {notice && <div className="alert alert-success">{notice}</div>}

          {detail && !editing && (
            <>
              <dl className="stat-grid" aria-label="Company facts">
                <div>
                  <dt className="text-xs text-muted">Company code</dt>
                  <dd>{detail.code}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Employees</dt>
                  <dd>{detail.counts?.employees ?? 0}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Users</dt>
                  <dd>{detail.counts?.users ?? 0}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Country</dt>
                  <dd>{detail.country}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Currency</dt>
                  <dd>{detail.currency ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Registered</dt>
                  <dd>{formatDate(detail.created_at)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Approved</dt>
                  <dd>{detail.approved_at ? formatDate(detail.approved_at) : "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Email</dt>
                  <dd>{detail.email}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">PAN</dt>
                  <dd>{revealed ? revealed.pan || "—" : detail.pan_number || "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">GSTIN</dt>
                  <dd>{revealed ? revealed.gst || "—" : detail.gst_number || "—"}</dd>
                </div>
              </dl>
              {detail.rejection_reason && (
                <p className="text-sm">
                  <strong>Rejection reason:</strong> {detail.rejection_reason}
                </p>
              )}
              {!revealed && (detail.pan_number || detail.gst_number) && (
                <button type="button" className="btn btn-sm btn-ghost" onClick={() => void reveal()} disabled={busy}>
                  Show PAN and GSTIN (recorded in the audit log)
                </button>
              )}

              {closing ? (
                <div className="card stack" aria-label="Deactivate company">
                  <div className="field">
                    <label htmlFor="company-close-reason">Reason for deactivating</label>
                    <textarea
                      id="company-close-reason"
                      value={reason}
                      maxLength={500}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </div>
                  <p className="text-sm text-muted">
                    Every user of this company is refused from their next request until it is reactivated.
                  </p>
                  <div className="row-end">
                    <button type="button" className="btn btn-ghost" onClick={() => setClosing(false)} disabled={busy}>
                      Cancel
                    </button>
                    <button type="button" className="btn btn-danger" onClick={() => void deactivate()} disabled={busy}>
                      Deactivate company
                    </button>
                  </div>
                </div>
              ) : (
                <div className="row-end">
                  {detail.status === "active" && !inactive && (
                    <button type="button" className="btn btn-outline" onClick={() => setClosing(true)} disabled={busy}>
                      Deactivate…
                    </button>
                  )}
                  {inactive && (
                    <button type="button" className="btn btn-outline" onClick={() => void reactivate()} disabled={busy}>
                      Reactivate company
                    </button>
                  )}
                  <button type="button" className="btn btn-primary" onClick={startEdit} disabled={busy}>
                    Edit details
                  </button>
                </div>
              )}
            </>
          )}

          {detail && editing && form && (
            <form onSubmit={(e) => void save(e)} className="stack" aria-label="Edit company">
              {PROFILE_FIELDS.map(({ key, label, required }, i) => (
                <div className="field" key={key}>
                  <label htmlFor={`company-${key}`}>{label}</label>
                  <input
                    id={`company-${key}`}
                    ref={i === 0 ? firstFieldRef : undefined}
                    required={required}
                    value={form[key]}
                    onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                  />
                </div>
              ))}
              <div className="field">
                <label htmlFor="company-country">Country</label>
                <select id="company-country" value={country} onChange={(e) => setCountry(e.target.value)}>
                  {!regions.data?.some((r) => r.code === country) && <option value={country}>{country}</option>}
                  {regions.data?.map((r) => (
                    <option key={r.code} value={r.code}>
                      {r.name} ({r.code})
                    </option>
                  ))}
                </select>
              </div>
              {revealed ? (
                <>
                  <div className="field">
                    <label htmlFor="company-pan">PAN</label>
                    <input id="company-pan" value={pan} maxLength={10} onChange={(e) => setPan(e.target.value)} />
                  </div>
                  <div className="field">
                    <label htmlFor="company-gst">GSTIN</label>
                    <input id="company-gst" value={gst} maxLength={15} onChange={(e) => setGst(e.target.value)} />
                  </div>
                </>
              ) : (
                <div className="row">
                  <span className="text-sm text-muted">PAN and GSTIN are hidden. Show them to correct them.</span>
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => void reveal()} disabled={busy}>
                    Show to correct
                  </button>
                </div>
              )}
              <div className="row-end">
                <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)} disabled={busy}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  {busy ? "Saving…" : "Save"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
