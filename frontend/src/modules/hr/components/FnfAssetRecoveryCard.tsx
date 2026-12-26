import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCan } from "../../../app/useCan";
import { parseApiError } from "../../../shared/api/errors";
import { listEmployeeAssets, overrideAssetFnf, type AssetAssignmentItem } from "../assetApi";

/**
 * Package 25 (finding 9): the asset recoveries that go into the final settlement, and the
 * override HR (or whoever holds hr.asset_recovery) uses to change one. The server works out
 * the settlement again; this screen does no money arithmetic.
 */
export function FnfAssetRecoveryCard({ employeeId }: { employeeId: string }) {
  const canSee = useCan("hr.employees", "view", "team");
  const canOverride = useCan("hr.asset_recovery", "operate", "company");
  const queryClient = useQueryClient();
  const assets = useQuery({
    queryKey: ["assets", "employee", employeeId, "all"],
    queryFn: () => listEmployeeAssets(employeeId, false),
    enabled: canSee,
  });
  const rows = (assets.data ?? []).filter(
    (a) => a.outcome === "lost" || a.outcome === "damaged" || a.fnf_override_amount !== null,
  );
  if (rows.length === 0) return null;
  return (
    <section aria-labelledby="fnf-asset-recovery" style={{ marginBottom: "16px" }}>
      <h5 id="fnf-asset-recovery" style={{ fontSize: "0.85rem", margin: "0 0 0.5rem" }}>
        Asset recoveries in this settlement
      </h5>
      <ul style={{ margin: 0, padding: 0, listStyle: "none", fontSize: "0.85rem" }}>
        {rows.map((a) => (
          <RecoveryRow
            key={a.id}
            row={a}
            canOverride={canOverride}
            onSaved={() => {
              void queryClient.invalidateQueries({ queryKey: ["assets", "employee", employeeId] });
              void queryClient.invalidateQueries({ queryKey: ["fnf", employeeId] });
            }}
          />
        ))}
      </ul>
    </section>
  );
}

function RecoveryRow({
  row,
  canOverride,
  onSaved,
}: {
  row: AssetAssignmentItem;
  canOverride: boolean;
  onSaved: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const label = `${row.asset_code ?? ""} ${row.asset_name ?? ""}`.trim();

  async function save() {
    setError(null);
    if (!amount.trim() || !reason.trim()) {
      setError("Give the amount and the reason.");
      return;
    }
    setSaving(true);
    try {
      await overrideAssetFnf(row.id, amount.trim(), reason.trim());
      setEditing(false);
      setAmount("");
      setReason("");
      onSaved();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <li style={{ padding: "6px 0", borderBottom: "1px solid #e2e8f0" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: "8px" }}>
        <span>
          {label} ({row.waived ? "waived" : row.outcome})
        </span>
        <strong>Recovery {row.effective_recovery_amount}</strong>
      </div>
      {row.fnf_override_amount !== null && (
        <div className="text-xs text-muted">Changed for the settlement: {row.fnf_override_reason}</div>
      )}
      {canOverride && !editing && (
        <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>
          Change recovery for {label}
        </button>
      )}
      {canOverride && editing && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", marginTop: "6px" }}>
          <label>
            New recovery amount
            <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
          <label>
            Reason
            <input value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button type="button" className="btn btn-sm btn-primary" disabled={saving} onClick={() => void save()}>
            Save
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setEditing(false)}>
            Cancel
          </button>
          {error && (
            <p role="alert" style={{ color: "#b91c1c", margin: 0 }}>
              {error}
            </p>
          )}
        </div>
      )}
    </li>
  );
}
