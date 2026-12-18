import { useEffect, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { getCompanySettings } from "../../identity/api";
import { cancelProfileChange, listMyProfileChanges, requestProfileChange, type ProfileChange } from "../api";
import { useCan } from "../../../app/useCan";

/**
 * My profile changes (phase 4, package 4.3). The fields the company has set to need
 * approval are changed here: the request goes to the employee's approvers and is applied
 * once approved. Every other contact field is still edited directly on the profile.
 */

const LABELS: Record<string, string> = {
  first_name: "First name",
  last_name: "Last name",
  personal_email: "Personal email",
  phone: "Phone",
  gender: "Gender",
};
const STATUS: Record<ProfileChange["status"], string> = {
  pending: "Waiting for approval",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

export function MyProfileChangesPage() {
  const [fields, setFields] = useState<string[] | null>(null);
  const [requests, setRequests] = useState<ProfileChange[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const canChange = useCan("hr.profile_changes", "operate", "own");
  const canReadSettings = useCan("company.profile", "view");
  const canRequest = canChange && canReadSettings;

  async function reload() {
    setRequests(await listMyProfileChanges());
  }

  useEffect(() => {
    if (canRequest) {
      getCompanySettings()
        .then((settings) => {
          const setting = settings.find((s) => s.key === "hr.profile_fields_needing_approval");
          setFields(Array.isArray(setting?.value) ? (setting.value as unknown as string[]) : []);
        })
        .catch((err: unknown) => setError(parseApiError(err).message));
    }
    reload().catch(() => setRequests([]));
  }, [canRequest]);

  const changes = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim() !== ""));
  const waiting = requests.some((r) => r.status === "pending");

  async function send() {
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      await requestProfileChange(changes, reason.trim() || null);
      setValues({});
      setReason("");
      setStatus("Change request sent for approval.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function cancel(id: string) {
    setError(null);
    try {
      await cancelProfileChange(id);
      setStatus("Change request cancelled.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title="My profile changes"
          action={
            canRequest && fields && fields.length > 0 ? (
              <button
                type="button"
                onClick={send}
                disabled={busy || waiting || Object.keys(changes).length === 0}
                className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
              >
                {busy ? "Sending…" : "Send for approval"}
              </button>
            ) : undefined
          }
        />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-3xl">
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

        {canRequest && (
        <section aria-labelledby="pc-request" className="mb-8">
          <h2 id="pc-request" className="text-base font-semibold text-slate-900">
            Request a change
          </h2>
          <p className="text-sm text-slate-500 mb-3">
            These details need approval before they change. Edit everything else on your profile.
          </p>
          {fields === null ? (
            !error && <p className="text-slate-400">Loading…</p>
          ) : fields.length === 0 ? (
            <p className="text-sm text-slate-600">
              Nothing on your profile needs approval. You can edit your details directly.
            </p>
          ) : (
            <>
              {waiting && (
                <p className="text-sm text-slate-500 mb-3">
                  You have a request waiting. Cancel it to send a new one.
                </p>
              )}
              {fields.map((field) => (
                <div key={field} className="mb-3">
                  <label htmlFor={`pc-${field}`} className="block text-sm text-slate-800 mb-1">
                    New {LABELS[field]?.toLowerCase() ?? field}
                  </label>
                  <input
                    id={`pc-${field}`}
                    value={values[field] ?? ""}
                    disabled={waiting}
                    onChange={(e) => setValues((v) => ({ ...v, [field]: e.target.value }))}
                    className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
                  />
                </div>
              ))}
              <label htmlFor="pc-reason" className="block text-sm text-slate-800 mb-1">
                Reason (optional)
              </label>
              <input
                id="pc-reason"
                value={reason}
                disabled={waiting}
                onChange={(e) => setReason(e.target.value)}
                maxLength={500}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
              />
            </>
          )}
        </section>
        )}

        <section aria-labelledby="pc-history" className="mb-8">
          <h2 id="pc-history" className="text-base font-semibold text-slate-900">
            My requests
          </h2>
          <p className="text-sm text-slate-500 mb-3">What you asked for and what was decided.</p>
          {requests.length === 0 ? (
            <p className="text-sm text-slate-600">No change requests yet.</p>
          ) : (
            <table className="w-full text-left text-sm border-t border-slate-200">
              <thead className="text-slate-500">
                <tr className="border-b border-slate-200">
                  <th className="py-2 pr-4 font-medium">Change</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 pr-4 font-medium" />
                </tr>
              </thead>
              <tbody>
                {requests.map((r) => (
                  <tr key={r.id} className="border-b border-slate-200">
                    <td className="py-2 pr-4">
                      {r.fields.map((f) => `${LABELS[f] ?? f}: ${r.changes[f]}`).join(", ")}
                    </td>
                    <td className="py-2 pr-4">{STATUS[r.status]}</td>
                    <td className="py-2 pr-4">
                      {r.status === "pending" && canChange && (
                        <button
                          type="button"
                          onClick={() => cancel(r.id)}
                          className="text-sm text-red-700 hover:underline"
                        >
                          Cancel
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </div>
  );
}
