import { useCallback, useEffect, useState, type FormEvent } from "react";
import { parseApiError } from "../../../shared/api/errors";
import {
  DOCUMENT_TYPES,
  UPLOAD_ACCEPT,
  UPLOAD_HINT,
  deleteEmployeeDocument,
  downloadEmployeeDocument,
  fetchEmployeeDocuments,
  uploadEmployeeDocument,
  type EmployeeDocument,
} from "../../platform/api";

/**
 * An employee's documents (package 1.10, closes the 2.5 screen gaps): list, upload,
 * download, and (HR) delete. The server decides who may do what; a refusal shows its
 * message. Wrong file type (422) and too large (413) show the server's message too.
 */
export function EmployeeDocumentsCard({
  employeeId,
  canManage,
  canUpload = true,
}: {
  employeeId: string;
  canManage: boolean;
  /** Hidden when the matrix gives no operate access to hr.employee_documents. */
  canUpload?: boolean;
}) {
  const [docs, setDocs] = useState<EmployeeDocument[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [docType, setDocType] = useState("id_proof");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [inputKey, setInputKey] = useState(0);

  const load = useCallback(async () => {
    try {
      setDocs(await fetchEmployeeDocuments(employeeId));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [employeeId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function upload(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const created = await uploadEmployeeDocument(employeeId, {
        file,
        document_type: docType,
        name: name.trim() || file.name,
      });
      setDocs((current) => [created, ...(current ?? [])]);
      setFile(null);
      setName("");
      setInputKey((k) => k + 1);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function act(fn: () => Promise<void>) {
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <div className="card stack" style={{ padding: "1.5rem" }}>
      <h3>Documents</h3>
      {error && <div className="alert alert-error">{error}</div>}

      {canUpload && (
      <form className="row" style={{ gap: 12, flexWrap: "wrap", alignItems: "flex-end" }} onSubmit={upload}>
        <div className="field">
          <label htmlFor="doc_file">File</label>
          <input
            key={inputKey}
            id="doc_file"
            type="file"
            accept={UPLOAD_ACCEPT}
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <span className="text-sm">{UPLOAD_HINT}</span>
        </div>
        <div className="field">
          <label htmlFor="doc_type">Type</label>
          <select id="doc_type" value={docType} onChange={(e) => setDocType(e.target.value)}>
            {Object.entries(DOCUMENT_TYPES).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="doc_name">Name</label>
          <input id="doc_name" value={name} maxLength={255} onChange={(e) => setName(e.target.value)} placeholder="Defaults to the file name" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={!file || busy}>
          {busy ? "Uploading…" : "Upload"}
        </button>
      </form>
      )}

      {docs && docs.length === 0 && <p>No documents yet.</p>}
      {docs && docs.length > 0 && (
        <table className="table" aria-label="Documents">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Added</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id}>
                <td>{d.name}</td>
                <td>{DOCUMENT_TYPES[d.document_type] ?? d.document_type}</td>
                <td>{new Date(d.created_at).toLocaleDateString()}</td>
                <td className="row" style={{ gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-link"
                    aria-label={`Download ${d.name}`}
                    onClick={() => void act(() => downloadEmployeeDocument(employeeId, d.id, d.name))}
                  >
                    Download
                  </button>
                  {canManage && (
                    <button
                      type="button"
                      className="btn btn-link text-error"
                      aria-label={`Delete ${d.name}`}
                      onClick={() =>
                        void act(async () => {
                          await deleteEmployeeDocument(employeeId, d.id);
                          setDocs((current) => (current ?? []).filter((x) => x.id !== d.id));
                        })
                      }
                    >
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
