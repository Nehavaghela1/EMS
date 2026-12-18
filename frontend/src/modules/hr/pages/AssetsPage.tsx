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
import {
  createAsset,
  issueAsset,
  listAssets,
  returnAsset,
  waiveAsset,
  type AssetItem,
} from "../assetApi";
import { listEmployees } from "../api";
import { SavedViews } from "../../../shared/components/SavedViews";
import { applyViewColumns, applyViewCriteria, cellText, viewColumnsOf, type AppliedView } from "../../../shared/components/savedViewRules";

export function AssetsPage() {
  const qc = useQueryClient();
  const canWaive = useCan("hr.asset_recovery");
  const [q, setQ] = useState("");
  const [savedView, setSavedView] = useState<AppliedView | null>(null);
  const [category, setCategory] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [issueTarget, setIssueTarget] = useState<AssetItem | null>(null);
  const [returnTarget, setReturnTarget] = useState<AssetItem | null>(null);

  // Create form
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [cat, setCat] = useState("laptop");

  // Issue form
  const [empId, setEmpId] = useState("");

  // Return form
  const [outcome, setOutcome] = useState<"returned" | "lost" | "damaged">("returned");
  const [recoveryAmount, setRecoveryAmount] = useState("");
  const [waiveReason, setWaiveReason] = useState("");

  const assetsQuery = useQuery({
    queryKey: ["assets", q, category, statusFilter],
    queryFn: () =>
      listAssets({
        q: q || undefined,
        category: category || undefined,
        status: statusFilter || undefined,
      }),
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "asset-issue"],
    queryFn: () => listEmployees({ page: 1, limit: 100 }),
  });

  const createMut = useMutation({
    mutationFn: () => createAsset({ asset_code: code, name, category: cat }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      setCreateOpen(false);
      setCode("");
      setName("");
    },
  });

  const issueMut = useMutation({
    mutationFn: () => issueAsset(issueTarget!.id, { employee_id: empId }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      setIssueTarget(null);
      setEmpId("");
    },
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
    },
  });

  const waiveMut = useMutation({
    mutationFn: () => waiveAsset(returnTarget!.open_assignment!.id, waiveReason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assets"] });
      setReturnTarget(null);
      setWaiveReason("");
    },
  });

  const columns: DataTableColumn<AssetItem>[] = [
    { key: "asset_code", header: "Code", render: (a) => <span className="font-mono text-xs">{a.asset_code}</span> },
    { key: "name", header: "Name", render: (a) => <span className="font-medium">{a.name}</span> },
    { key: "category", header: "Category", render: (a) => a.category },
    { key: "status", header: "Status", render: (a) => a.status },
    {
      key: "actions",
      header: "Actions",
      render: (a) =>
        a.open_assignment ? (
          <Button size="sm" variant="secondary" onClick={() => setReturnTarget(a)}>
            Resolve / Return
          </Button>
        ) : (
          <Button size="sm" variant="primary" onClick={() => setIssueTarget(a)}>
            Issue
          </Button>
        ),
    },
  ];

  const assets = assetsQuery.data ?? [];
  const employees = employeesQuery.data?.items ?? [];

  return (
    <PageShell>
      <PageHeader
        actions={
          <Button variant="primary" onClick={() => setCreateOpen(true)}>
            Add Asset
          </Button>
        }
      />

      <Card>
        <div className="flex flex-wrap gap-3 mb-4">
          <input
            type="text"
            placeholder="Search by code or name..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="rounded-md border border-border bg-surface px-3 py-2 text-body text-text-primary"
          />
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-44">
            <option value="">All categories</option>
            <option value="laptop">Laptop</option>
            <option value="id_card">ID Card</option>
            <option value="sim_card">SIM Card</option>
            <option value="uniform">Uniform</option>
            <option value="tools">Tools</option>
          </Select>
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-44">
            <option value="">All statuses</option>
            <option value="available">Available</option>
            <option value="assigned">Assigned</option>
            <option value="lost">Lost</option>
          </Select>
        </div>

        <div className="mb-3">
          <SavedViews entity="assets" columns={viewColumnsOf(columns)} onChange={setSavedView} />
        </div>
        {assets.length === 0 ? (
          <EmptyState title="No assets found" description="Add a company asset to start tracking." />
        ) : (
          <DataTable<AssetItem>
            columns={applyViewColumns(columns, savedView)}
            rows={applyViewCriteria(assets, savedView, cellText(columns))}
            rowKey={(a) => a.id}
          />
        )}
      </Card>

      <Drawer open={createOpen} onClose={() => setCreateOpen(false)} title="Add Company Asset">
        <div className="flex flex-col gap-3">
          <FormRow label="Asset Code" required>
            <input
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
            />
          </FormRow>
          <FormRow label="Name" required>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
            />
          </FormRow>
          <FormRow label="Category" required>
            <Select value={cat} onChange={(e) => setCat(e.target.value)}>
              <option value="laptop">Laptop</option>
              <option value="id_card">ID Card</option>
              <option value="sim_card">SIM Card</option>
              <option value="uniform">Uniform</option>
              <option value="tools">Tools</option>
            </Select>
          </FormRow>
          <Button variant="primary" onClick={() => createMut.mutate()} disabled={!code || !name}>
            Save Asset
          </Button>
        </div>
      </Drawer>

      <Drawer
        open={Boolean(issueTarget)}
        onClose={() => setIssueTarget(null)}
        title={`Issue ${issueTarget?.name ?? ""}`}
      >
        <div className="flex flex-col gap-3">
          <FormRow label="Employee" required>
            <Select value={empId} onChange={(e) => setEmpId(e.target.value)}>
              <option value="">Select employee...</option>
              {employees.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.employee_code} — {e.first_name} {e.last_name}
                </option>
              ))}
            </Select>
          </FormRow>
          <Button variant="primary" onClick={() => issueMut.mutate()} disabled={!empId}>
            Issue Asset
          </Button>
        </div>
      </Drawer>

      <Drawer
        open={Boolean(returnTarget)}
        onClose={() => setReturnTarget(null)}
        title={`Resolve ${returnTarget?.name ?? ""}`}
      >
        <div className="flex flex-col gap-4">
          <FormRow label="Outcome">
            <Select
              value={outcome}
              onChange={(e) => setOutcome(e.target.value as "returned" | "lost" | "damaged")}
            >
              <option value="returned">Returned</option>
              <option value="damaged">Damaged</option>
              <option value="lost">Lost</option>
            </Select>
          </FormRow>
          {outcome !== "returned" && (
            <FormRow label="Recovery Amount">
              <input
                type="text"
                value={recoveryAmount}
                onChange={(e) => setRecoveryAmount(e.target.value)}
                className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
            </FormRow>
          )}
          <Button variant="primary" onClick={() => returnMut.mutate()}>
            Confirm Return / Outcome
          </Button>

          {canWaive && (
            <div className="border-t border-border pt-4 flex flex-col gap-3">
              <FormRow label="Waive Reason">
                <input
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
                Waive Asset Recovery
              </Button>
            </div>
          )}
        </div>
      </Drawer>
    </PageShell>
  );
}
