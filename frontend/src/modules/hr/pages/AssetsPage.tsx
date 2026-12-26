import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  DataTable,
  Drawer,
  EmptyState,
  FormRow,
  PageHeader,
  PageShell,
  Select,
  type DataTableColumn,
} from "../../../shared/ui";
import { useCan } from "../../../app/useCan";
import { useMoney } from "../../../shared/hooks/useMoney";
import { parseApiError } from "../../../shared/api/errors";
import {
  createAssetInCategory,
  issueAsset,
  listAssetCategories,
  listAssetsWithValue,
  returnAsset,
  waiveAsset,
  type AssetWithValue,
} from "../assetApi";
import { listEmployees } from "../api";
import { AssetEditDrawer } from "../components/AssetEditDrawer";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";

/**
 * The company asset register (package 6). Categories are records the admin keeps on the
 * Categories screen; the current value is the server's depreciated figure. Issuing and
 * taking back an asset need hr.asset_assign, waiving a recovery hr.asset_waive: without
 * the grant the control is not drawn at all.
 */
export function AssetsPage() {
  const qc = useQueryClient();
  const { money } = useMoney();
  const canAdd = useCan("hr.employees", "operate", "company");
  const canAssign = useCan("hr.asset_assign", "operate", "team");
  const canWaive = useCan("hr.asset_waive", "operate", "company");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [issueTarget, setIssueTarget] = useState<AssetWithValue | null>(null);
  const [returnTarget, setReturnTarget] = useState<AssetWithValue | null>(null);
  const [editTarget, setEditTarget] = useState<AssetWithValue | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Create form
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [catId, setCatId] = useState("");
  const [purchaseDate, setPurchaseDate] = useState("");
  const [purchaseAmount, setPurchaseAmount] = useState("");

  // Issue form
  const [empId, setEmpId] = useState("");

  // Return form
  const [outcome, setOutcome] = useState<"returned" | "lost" | "damaged">("returned");
  const [recoveryAmount, setRecoveryAmount] = useState("");
  const [waiveReason, setWaiveReason] = useState("");

  const assetsQuery = useQuery({
    queryKey: ["assets", q, category, statusFilter],
    queryFn: () =>
      listAssetsWithValue({
        q: q || undefined,
        category: category || undefined,
        status: statusFilter || undefined,
      }),
  });

  const categoriesQuery = useQuery({
    queryKey: ["asset-categories"],
    queryFn: listAssetCategories,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "asset-issue"],
    queryFn: () => listEmployees({ page: 1, limit: 100 }),
    enabled: canAssign && Boolean(issueTarget),
  });

  const onError = (err: unknown) => setError(parseApiError(err).message);

  const createMut = useMutation({
    mutationFn: () =>
      createAssetInCategory({
        asset_code: code.trim(),
        name: name.trim(),
        category_id: catId,
        purchase_date: purchaseDate || null,
        purchase_amount: purchaseAmount.trim() || null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      qc.invalidateQueries({ queryKey: ["asset-categories"] });
      setCreateOpen(false);
      setCode("");
      setName("");
      setPurchaseDate("");
      setPurchaseAmount("");
      setError(null);
    },
    onError,
  });

  const issueMut = useMutation({
    mutationFn: () => issueAsset(issueTarget!.id, { employee_id: empId }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      setIssueTarget(null);
      setEmpId("");
      setError(null);
    },
    onError,
  });

  const returnMut = useMutation({
    mutationFn: () =>
      returnAsset(returnTarget!.open_assignment!.id, {
        outcome,
        recovery_amount: recoveryAmount || null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      setReturnTarget(null);
      setRecoveryAmount("");
      setError(null);
    },
    onError,
  });

  const waiveMut = useMutation({
    mutationFn: () => waiveAsset(returnTarget!.open_assignment!.id, waiveReason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      setReturnTarget(null);
      setWaiveReason("");
      setError(null);
    },
    onError,
  });

  const categories = categoriesQuery.data ?? [];
  const activeCategories = categories.filter((c) => c.is_active);

  const columns: DataTableColumn<AssetWithValue>[] = [
    { key: "asset_code", header: "Code", render: (a) => <span className="font-mono text-xs">{a.asset_code}</span> },
    { key: "name", header: "Name", render: (a) => <span className="font-medium">{a.name}</span> },
    { key: "category", header: "Category", render: (a) => a.category_name ?? a.category },
    { key: "status", header: "Status", render: (a) => a.status },
    {
      key: "current_value",
      header: "Current value",
      render: (a) =>
        a.valuation?.current_value != null ? (
          money(a.valuation.current_value)
        ) : (
          <span className="text-text-muted">
            {a.valuation?.purchase_amount == null ? "No purchase amount" : "Rate not set"}
          </span>
        ),
    },
  ];
  if (canAssign || canWaive || canAdd) {
    columns.push({
      key: "actions",
      header: "Actions",
      render: (a) => (
        <span className="flex gap-2">
          {a.open_assignment && (canAssign || canWaive) ? (
            <Button size="sm" variant="secondary" onClick={() => setReturnTarget(a)}>
              Resolve / Return
            </Button>
          ) : !a.open_assignment && canAssign && a.status === "available" ? (
            <Button size="sm" variant="primary" onClick={() => setIssueTarget(a)}>
              Assign
            </Button>
          ) : null}
          {canAdd && (
            <Button size="sm" variant="ghost" onClick={() => setEditTarget(a)}>
              Edit
            </Button>
          )}
        </span>
      ),
    });
  }

  const assets = assetsQuery.data ?? [];
  const employees = employeesQuery.data?.items ?? [];
  const list = useListView({ entity: "assets", columns, rows: assets, rowKey: (a: AssetWithValue) => a.id });

  return (
    <PageShell>
      <PageHeader
        actions={
          canAdd ? (
            <Button variant="primary" onClick={() => setCreateOpen(true)}>
              Add asset
            </Button>
          ) : undefined
        }
      />

      {error && (
        <p role="alert" className="text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
          {error}
        </p>
      )}

      <Card>
        <div className="flex flex-wrap gap-3 mb-4">
          <input
            type="text"
            aria-label="Search assets"
            placeholder="Search by code or name..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="rounded-md border border-border bg-surface px-3 py-2 text-body text-text-primary"
          />
          <Select
            aria-label="Category filter"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-44"
          >
            <option value="">All categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.name}>
                {c.name}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Status filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-44"
          >
            <option value="">All statuses</option>
            <option value="available">Available</option>
            <option value="assigned">Assigned</option>
            <option value="lost">Lost</option>
          </Select>
        </div>

        <ListHeader list={list} />
        {assets.length === 0 ? (
          <EmptyState title="No assets found" description="Add a company asset to start tracking." />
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

      {canAdd && (
        <Drawer open={createOpen} onClose={() => setCreateOpen(false)} title="Add company asset">
          <div className="flex flex-col gap-3">
            <FormRow label="Asset code" htmlFor="asset-code" required>
              <input
                id="asset-code"
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
            </FormRow>
            <FormRow label="Name" htmlFor="asset-name" required>
              <input
                id="asset-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
            </FormRow>
            <FormRow
              label="Category"
              htmlFor="asset-category"
              required
              helpText={activeCategories.length === 0 ? "Create a category on the Categories screen first." : undefined}
            >
              <Select id="asset-category" value={catId} onChange={(e) => setCatId(e.target.value)}>
                <option value="">Choose a category…</option>
                {activeCategories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </FormRow>
            <FormRow label="Purchase date" htmlFor="asset-purchase-date">
              <input
                id="asset-purchase-date"
                type="date"
                value={purchaseDate}
                onChange={(e) => setPurchaseDate(e.target.value)}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
            </FormRow>
            <FormRow label="Purchase amount" htmlFor="asset-purchase-amount">
              <input
                id="asset-purchase-amount"
                type="text"
                inputMode="decimal"
                value={purchaseAmount}
                onChange={(e) => setPurchaseAmount(e.target.value)}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
            </FormRow>
            <Button
              variant="primary"
              onClick={() => createMut.mutate()}
              disabled={!code.trim() || !name.trim() || !catId}
            >
              Save asset
            </Button>
          </div>
        </Drawer>
      )}

      {editTarget && (
        <AssetEditDrawer
          asset={editTarget}
          onClose={() => setEditTarget(null)}
          onSaved={() => {
            setEditTarget(null);
            void qc.invalidateQueries({ queryKey: ["assets"] });
          }}
        />
      )}

      {canAssign && (
        <Drawer
          open={Boolean(issueTarget)}
          onClose={() => setIssueTarget(null)}
          title={`Assign ${issueTarget?.name ?? ""}`}
        >
          <div className="flex flex-col gap-3">
            <FormRow label="Employee" htmlFor="asset-employee" required>
              <Select id="asset-employee" value={empId} onChange={(e) => setEmpId(e.target.value)}>
                <option value="">Select employee...</option>
                {employees.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.employee_code} — {e.first_name} {e.last_name}
                  </option>
                ))}
              </Select>
            </FormRow>
            <Button variant="primary" onClick={() => issueMut.mutate()} disabled={!empId}>
              Assign asset
            </Button>
          </div>
        </Drawer>
      )}

      <Drawer
        open={Boolean(returnTarget)}
        onClose={() => setReturnTarget(null)}
        title={`Resolve ${returnTarget?.name ?? ""}`}
      >
        <div className="flex flex-col gap-4">
          {canAssign && (
            <>
              <FormRow label="Outcome" htmlFor="asset-outcome">
                <Select
                  id="asset-outcome"
                  value={outcome}
                  onChange={(e) => setOutcome(e.target.value as "returned" | "lost" | "damaged")}
                >
                  <option value="returned">Returned</option>
                  <option value="damaged">Damaged</option>
                  <option value="lost">Lost</option>
                </Select>
              </FormRow>
              {outcome !== "returned" && (
                <FormRow label="Recovery amount" htmlFor="asset-recovery">
                  <input
                    id="asset-recovery"
                    type="text"
                    inputMode="decimal"
                    value={recoveryAmount}
                    onChange={(e) => setRecoveryAmount(e.target.value)}
                    className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
                  />
                </FormRow>
              )}
              <Button variant="primary" onClick={() => returnMut.mutate()}>
                Confirm return / outcome
              </Button>
            </>
          )}

          {canWaive && (
            <div className="border-t border-border pt-4 flex flex-col gap-3">
              <FormRow label="Waive reason" htmlFor="asset-waive-reason">
                <input
                  id="asset-waive-reason"
                  type="text"
                  value={waiveReason}
                  onChange={(e) => setWaiveReason(e.target.value)}
                  className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
                />
              </FormRow>
              <Button
                variant="secondary"
                onClick={() => waiveMut.mutate()}
                disabled={!waiveReason.trim()}
              >
                Waive asset recovery
              </Button>
            </div>
          )}
        </div>
      </Drawer>
    </PageShell>
  );
}
