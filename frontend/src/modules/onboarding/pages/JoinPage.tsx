import { useEffect, useState, type FormEvent } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { joinSubmitDetails, joinUpload, joinView, type JoinView } from "../api";

/**
 * Package 21: the candidate's own pre-joining form (public, no sign-in). The invite
 * link carries its secret in the address fragment (`/join#<secret>`), which a browser
 * never sends to any server; this page reads it from there and sends it only in the
 * request body (O13). It is never put in a query string and never logged.
 */

const DOC_STATUS_LABELS: Record<JoinView["documents"][number]["status"], string> = {
  required: "Not uploaded yet",
  uploaded: "Uploaded, waiting for review",
  verified: "Verified",
  rejected: "Rejected, please upload again",
};

function tokenFromHash(): string {
  return window.location.hash.replace(/^#/, "").trim();
}

export function JoinPage() {
  const [token] = useState(tokenFromHash);
  const [view, setView] = useState<JoinView | null>(null);
  const [invalid, setInvalid] = useState(token.length === 0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [phone, setPhone] = useState("");
  const [details, setDetails] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "error" | "done"; text: string } | null>(null);

  useEffect(() => {
    if (!token) return;
    let alive = true;
    joinView(token)
      .then((v) => {
        if (!alive) return;
        setView(v);
        setPhone(v.phone ?? "");
        setDetails(v.details);
      })
      .catch((err) => {
        if (!alive) return;
        const parsed = parseApiError(err);
        if (parsed.status === 404) setInvalid(true);
        else setLoadError(parsed.message);
      });
    return () => {
      alive = false;
    };
  }, [token]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!view) return;
    setMessage(null);
    const missing = view.required_details.filter((k) => !(details[k] ?? "").trim());
    if (missing.length > 0) {
      setMessage({ kind: "error", text: `Please fill in: ${missing.map((k) => view.detail_fields[k] ?? k).join(", ")}.` });
      return;
    }
    setBusy(true);
    try {
      const filled = Object.fromEntries(Object.entries(details).filter(([, v]) => v.trim() !== "").map(([k, v]) => [k, v.trim()]));
      const next = await joinSubmitDetails({ token, phone: phone.trim() || null, details: filled });
      setView(next);
      setMessage({ kind: "done", text: "Thank you. Your details are saved." });
    } catch (err) {
      setMessage({ kind: "error", text: parseApiError(err).message });
    } finally {
      setBusy(false);
    }
  }

  async function upload(documentId: string, file: File) {
    setMessage(null);
    setBusy(true);
    try {
      setView(await joinUpload(token, documentId, file));
      setMessage({ kind: "done", text: `${file.name} uploaded.` });
    } catch (err) {
      setMessage({ kind: "error", text: parseApiError(err).message });
    } finally {
      setBusy(false);
    }
  }

  if (invalid) {
    return (
      <main className="auth-page">
        <div className="card stack" style={{ maxWidth: 560, margin: "3rem auto" }}>
          <h1>This link is not valid</h1>
          <p>It may have expired or been replaced by a newer invite. Please ask the company's HR team to send you a new one.</p>
        </div>
      </main>
    );
  }
  if (loadError) {
    return (
      <main className="auth-page">
        <div className="card stack" style={{ maxWidth: 560, margin: "3rem auto" }}>
          <p role="alert">{loadError}</p>
        </div>
      </main>
    );
  }
  if (!view) return <p aria-busy="true">Loading…</p>;

  return (
    <main className="auth-page">
      <div className="card stack" style={{ maxWidth: 720, margin: "2rem auto" }}>
        <h1>Welcome, {view.first_name}</h1>
        <p>
          You join {view.company_name}
          {view.position ? ` as ${view.position}` : ""} on {formatDate(view.joining_date)}.
        </p>
        {!view.can_submit && <p role="status">This form is closed. Thank you.</p>}
        {message && (
          <p role={message.kind === "error" ? "alert" : "status"} className={message.kind === "error" ? "text-danger" : undefined}>
            {message.text}
          </p>
        )}

        <form onSubmit={(e) => void submit(e)} aria-label="Your details" className="stack" noValidate>
          <h2>Your details</h2>
          <div className="field">
            <label htmlFor="join-phone">Phone</label>
            <input id="join-phone" value={phone} maxLength={20} disabled={!view.can_submit} onChange={(e) => setPhone(e.target.value)} />
          </div>
          {Object.entries(view.detail_fields).map(([k, label]) => {
            const required = view.required_details.includes(k);
            return (
              <div className="field" key={k}>
                <label htmlFor={`join-${k}`}>
                  {label}
                  {required ? " *" : ""}
                </label>
                <input
                  id={`join-${k}`}
                  value={details[k] ?? ""}
                  disabled={!view.can_submit}
                  onChange={(e) => setDetails((d) => ({ ...d, [k]: e.target.value }))}
                />
              </div>
            );
          })}
          {view.can_submit && (
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Save my details"}
            </button>
          )}
        </form>

        {view.documents.length > 0 && (
          <section aria-label="Your documents" className="stack">
            <h2>Your documents</h2>
            <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
              {view.documents.map((d) => (
                <li key={d.id}>
                  <strong>{d.label}</strong>
                  {d.is_mandatory ? " (mandatory)" : ""}: {DOC_STATUS_LABELS[d.status]}
                  {d.rejection_reason ? ` (${d.rejection_reason})` : ""}
                  {view.can_submit && d.status !== "verified" && (
                    <div>
                      <label htmlFor={`join-doc-${d.id}`}>Upload {d.label}</label>{" "}
                      <input
                        id={`join-doc-${d.id}`}
                        type="file"
                        accept=".pdf,.jpg,.jpeg,.png,.docx"
                        disabled={busy}
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          e.target.value = "";
                          if (file) void upload(d.id, file);
                        }}
                      />
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </main>
  );
}
