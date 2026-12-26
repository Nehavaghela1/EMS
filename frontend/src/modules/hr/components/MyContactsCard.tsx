import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import {
  addMyEmail,
  addMyPhone,
  deleteMyContact,
  getMyContacts,
  verifyMyEmail,
  type MyContact,
  type MyContacts,
} from "../api";

/**
 * My extra personal emails and phones (package 25 phase 3, finding 23). Employee persona:
 * own data only. A new email gets a code sent to that address, and counts as verified once
 * the code is entered here. The company setting "Who can edit contact details" may turn
 * editing off; the list then stays readable.
 */
export function MyContactsCard() {
  const [data, setData] = useState<MyContacts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [adding, setAdding] = useState<"email" | "phone" | null>(null);
  const [value, setValue] = useState("");
  const [codes, setCodes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setData(await getMyContacts());
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(done);
      await load();
      return true;
    } catch (err) {
      setError(parseApiError(err).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const kind = adding;
    if (!kind || !value.trim()) return;
    const ok = await run(
      () => (kind === "email" ? addMyEmail(value.trim(), "personal") : addMyPhone(value.trim(), "personal")),
      kind === "email" ? "We sent a code to that address. Enter it below to verify it." : "Phone added.",
    );
    if (ok) {
      setAdding(null);
      setValue("");
    }
  }

  const editable = data !== null && data.self_edit_contacts !== "off";
  const canAddEmail = editable && data !== null && data.emails.length < data.max_personal_emails;
  const canAddPhone = editable && data !== null && data.phones.length < data.max_phones;

  function row(c: MyContact) {
    return (
      <li key={c.id} className="row-between">
        <span>
          {c.value}
          {c.kind === "email" && (
            <span className={c.verified_at ? "badge badge-success" : "badge badge-warning"}>
              {c.verified_at ? "Verified" : "Not verified"}
            </span>
          )}
        </span>
        <span className="row">
          {c.kind === "email" && !c.verified_at && editable && (
            <>
              <label className="sr-only" htmlFor={`code-${c.id}`}>
                Code for {c.value}
              </label>
              <input
                id={`code-${c.id}`}
                inputMode="numeric"
                placeholder="Code"
                maxLength={12}
                value={codes[c.id] ?? ""}
                onChange={(e) => setCodes({ ...codes, [c.id]: e.target.value })}
              />
              <button
                type="button"
                className="btn btn-sm btn-outline"
                disabled={busy || !(codes[c.id] ?? "").trim()}
                onClick={() => void run(() => verifyMyEmail(c.id, (codes[c.id] ?? "").trim()), "Email verified.")}
              >
                Verify
              </button>
            </>
          )}
          {editable && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={busy}
              onClick={() => void run(() => deleteMyContact(c.id), "Removed.")}
            >
              Remove
            </button>
          )}
        </span>
      </li>
    );
  }

  return (
    <section className="card stack" aria-labelledby="my-contacts-title">
      <h2 id="my-contacts-title">My contact details</h2>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {notice && <div className="alert alert-success">{notice}</div>}
      {data === null && !error && <p className="text-muted">Loading…</p>}
      {data && (
        <>
          {!editable && (
            <p className="text-sm text-muted">Your company does not let employees edit contact details. Ask HR to change them.</p>
          )}
          <h3>Personal emails</h3>
          {data.emails.length === 0 ? (
            <p className="text-muted">No personal email added.</p>
          ) : (
            <ul className="stack" aria-label="Personal emails">
              {data.emails.map(row)}
            </ul>
          )}
          <h3>Phones</h3>
          {data.phones.length === 0 ? (
            <p className="text-muted">No extra phone added.</p>
          ) : (
            <ul className="stack" aria-label="Phones">
              {data.phones.map(row)}
            </ul>
          )}
          {adding ? (
            <form className="row" onSubmit={(e) => void add(e)} aria-label="Add contact">
              <label htmlFor="new-contact">{adding === "email" ? "Personal email" : "Phone"}</label>
              <input
                id="new-contact"
                type={adding === "email" ? "email" : "tel"}
                required
                value={value}
                onChange={(e) => setValue(e.target.value)}
              />
              <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                Add
              </button>
              <button type="button" className="btn btn-ghost btn-sm" data-esc-back onClick={() => setAdding(null)}>
                Cancel
              </button>
            </form>
          ) : (
            <div className="row">
              {canAddEmail && (
                <button type="button" className="btn btn-sm btn-outline" onClick={() => setAdding("email")}>
                  Add personal email
                </button>
              )}
              {canAddPhone && (
                <button type="button" className="btn btn-sm btn-outline" onClick={() => setAdding("phone")}>
                  Add phone
                </button>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
