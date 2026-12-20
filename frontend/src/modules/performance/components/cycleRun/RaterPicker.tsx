import { useCallback, useEffect, useState } from "react";
import { Button, DataTable, Drawer, Select } from "../../../../shared/ui";
import { parseApiError } from "../../../../shared/api/errors";
import { globalSearch, type SearchResultItem } from "../../../platform/api";
import { addRater, listRaters, listRaterTypes, removeRater, type RaterRow, type RaterType } from "../../api/raters";

/** Choose who gives one employee feedback in one cycle (D1). Who may choose, how many,
 * and the peer and reach rules are the server's; its refusal is shown word for word. */
export function RaterPicker({
  open,
  onClose,
  cycleId,
  employeeId,
  employeeName,
}: {
  open: boolean;
  onClose: () => void;
  cycleId: string;
  employeeId: string;
  employeeName: string;
}) {
  const [raters, setRaters] = useState<RaterRow[]>([]);
  const [types, setTypes] = useState<RaterType[]>([]);
  const [typeId, setTypeId] = useState("");
  const [q, setQ] = useState("");
  const [found, setFound] = useState<SearchResultItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setRaters(await listRaters(cycleId, employeeId));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [cycleId, employeeId]);

  useEffect(() => {
    if (!open) return;
    void load();
    listRaterTypes().then(
      (t) => {
        setTypes(t);
        setTypeId((cur) => cur || t[0]?.id || "");
      },
      () => setTypes([]),
    );
  }, [open, load]);

  const search = async () => {
    if (q.trim().length < 2) return;
    try {
      const res = await globalSearch(q.trim());
      setFound(res.results.filter((r) => r.type === "employee" && r.id !== employeeId));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  };

  const add = async (raterId: string) => {
    setBusy(true);
    setError(null);
    try {
      await addRater(cycleId, employeeId, raterId, typeId);
      await load();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    setBusy(true);
    setError(null);
    try {
      await removeRater(id);
      await load();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Drawer open={open} onClose={onClose} title={`Raters for ${employeeName}`} description="Each rater owes feedback for this person only.">
      <div className="flex flex-col gap-4">
        {error && (
          <p role="alert" className="m-0 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
            {error}
          </p>
        )}
        <DataTable
          rows={raters}
          rowKey={(r) => r.id}
          emptyTitle="No raters chosen yet"
          columns={[
            { key: "name", header: "Rater", render: (r) => r.rater_name ?? "Employee" },
            { key: "status", header: "Status", render: (r) => (r.status === "declined" ? "Declined" : "Chosen") },
            {
              key: "remove",
              header: "",
              align: "right",
              render: (r) => (
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void remove(r.id)}>
                  Remove
                </Button>
              ),
            },
          ]}
        />
        <div className="flex flex-col gap-2">
          <label htmlFor="rater-type" className="text-caption text-text-secondary">
            Rater type
          </label>
          <Select id="rater-type" value={typeId} onChange={(e) => setTypeId(e.target.value)}>
            {types.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </Select>
          <label htmlFor="rater-search" className="text-caption text-text-secondary">
            Find a person
          </label>
          <div className="flex gap-2">
            <input
              id="rater-search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void search();
              }}
              className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
            <Button variant="secondary" onClick={() => void search()} disabled={q.trim().length < 2}>
              Search
            </Button>
          </div>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {found.map((f) => (
              <li key={f.id} className="flex items-center justify-between gap-3">
                <span className="text-body text-text-primary">
                  {f.title}
                  {f.subtitle ? <span className="text-text-secondary"> · {f.subtitle}</span> : null}
                </span>
                <Button size="sm" variant="primary" disabled={busy || !typeId} onClick={() => void add(f.id)}>
                  Add
                </Button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Drawer>
  );
}
