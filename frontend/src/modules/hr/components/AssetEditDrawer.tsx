import { useState } from "react";
import { Button, Drawer, FormRow, Select } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { DateInput } from "../../../shared/components/DateInput";
import {
  MANUAL_ASSET_STATUSES,
  updateAsset,
  type AssetUpdateInput,
  type AssetWithValue,
} from "../assetApi";

const STATUS_LABEL: Record<string, string> = {
  available: "Available",
  assigned: "Assigned",
  damaged: "Damaged",
  lost: "Lost",
  retired: "Retired",
};

const INPUT = "w-full rounded-md border border-border bg-surface px-3 py-2 text-body";

/**
 * Edit an asset, or retire it or mark it lost (package 25 phase 3, finding 23). HR persona
 * (hr.employees, operate, company, the same guard as the route). The status of an asset an
 * employee still holds cannot be changed here: Return it first. Only changed fields are sent;
 * the server audits each edit by field name.
 */
export function AssetEditDrawer({
  asset,
  onClose,
  onSaved,
}: {
  asset: AssetWithValue;
  onClose: () => void;
  onSaved: () => void;
}) {
  const held = asset.status === "assigned" || Boolean(asset.open_assignment);
  const [form, setForm] = useState({
    name: asset.name,
    condition: asset.condition ?? "",
    status: asset.status,
    purchase_date: asset.purchase_date ?? "",
    purchase_amount: asset.purchase_amount ?? "",
    warranty_expiry: asset.warranty_expiry ?? "",
    notes: asset.notes ?? "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    const input: AssetUpdateInput = {};
    if (form.name.trim() !== asset.name) input.name = form.name.trim();
    if (form.condition.trim() !== (asset.condition ?? "")) input.condition = form.condition.trim();
    if (form.status !== asset.status) input.status = form.status;
    if (form.purchase_date && form.purchase_date !== (asset.purchase_date ?? "")) input.purchase_date = form.purchase_date;
    if (form.purchase_amount.trim() && form.purchase_amount.trim() !== (asset.purchase_amount ?? ""))
      input.purchase_amount = form.purchase_amount.trim();
    if (form.warranty_expiry && form.warranty_expiry !== (asset.warranty_expiry ?? ""))
      input.warranty_expiry = form.warranty_expiry;
    if (form.notes.trim() !== (asset.notes ?? "")) input.notes = form.notes.trim();
    if (Object.keys(input).length === 0) {
      onClose();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await updateAsset(asset.id, input);
      onSaved();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer open onClose={onClose} title={`Edit ${asset.name}`}>
      <div className="flex flex-col gap-3">
        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}
        <FormRow label="Name" htmlFor="asset-edit-name">
          <input
            id="asset-edit-name"
            className={INPUT}
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
        </FormRow>
        <FormRow label="Status" htmlFor="asset-edit-status">
          <Select
            id="asset-edit-status"
            value={form.status}
            disabled={held}
            onChange={(e) => setForm({ ...form, status: e.target.value })}
          >
            {held && <option value={asset.status}>{STATUS_LABEL[asset.status] ?? asset.status}</option>}
            {!held && !(MANUAL_ASSET_STATUSES as readonly string[]).includes(asset.status) && (
              <option value={asset.status}>{STATUS_LABEL[asset.status] ?? asset.status}</option>
            )}
            {!held &&
              MANUAL_ASSET_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
          </Select>
        </FormRow>
        {held && <p className="text-sm text-muted">This asset is with an employee. Return it before changing its status.</p>}
        <FormRow label="Condition" htmlFor="asset-edit-condition">
          <input
            id="asset-edit-condition"
            className={INPUT}
            value={form.condition}
            onChange={(e) => setForm({ ...form, condition: e.target.value })}
          />
        </FormRow>
        <FormRow label="Purchase date" htmlFor="asset-edit-purchase-date">
          <DateInput
            id="asset-edit-purchase-date"
            value={form.purchase_date}
            onChange={(e) => setForm({ ...form, purchase_date: e.target.value })}
          />
        </FormRow>
        <FormRow label="Purchase amount" htmlFor="asset-edit-amount">
          <input
            id="asset-edit-amount"
            className={INPUT}
            inputMode="decimal"
            value={form.purchase_amount}
            onChange={(e) => setForm({ ...form, purchase_amount: e.target.value })}
          />
        </FormRow>
        <FormRow label="Warranty ends" htmlFor="asset-edit-warranty">
          <DateInput
            id="asset-edit-warranty"
            value={form.warranty_expiry}
            onChange={(e) => setForm({ ...form, warranty_expiry: e.target.value })}
          />
        </FormRow>
        <FormRow label="Notes" htmlFor="asset-edit-notes">
          <textarea
            id="asset-edit-notes"
            className={INPUT}
            value={form.notes}
            onChange={(e) => setForm({ ...form, notes: e.target.value })}
          />
        </FormRow>
        <Button variant="primary" onClick={() => void save()} disabled={busy || !form.name.trim()}>
          {busy ? "Saving…" : "Save"}
        </Button>
      </div>
    </Drawer>
  );
}
