import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  DataTable,
  EmptyState,
  PageShell,
  Toggle,
  type DataTableColumn,
} from "../../../shared/ui";
import { Can } from "../../../app/Can";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { parseApiError } from "../../../shared/api/errors";
import {
  createMultiRaterType,
  deleteAppraisalTemplate,
  duplicateAppraisalTemplate,
  listAppraisalTemplates,
  listMultiRaterTypes,
  type AppraisalTemplate,
} from "../templateApi";
import { TemplateWizard } from "../components/TemplateWizard";

const CONFIGURE = { k: "performance.cycles", level: "configure", scope: "company" } as const;

function reviewTypes(t: AppraisalTemplate): string {
  return [
    t.includes_self_review && "Self",
    t.includes_multi_rater && "Multi-rater",
    t.includes_manager_review && "Manager",
    t.includes_normalization && "Normalization",
  ]
    .filter(Boolean)
    .join(", ");
}

/** Appraisal templates (PERFORMANCE_SPEC section 2). The navbar already names
 * the page, so there is no page heading here (Rule A2). */
export function AppraisalTemplatesPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"templates" | "rater_types">("templates");
  const [wizard, setWizard] = useState<{ open: boolean; id: string | null }>({
    open: false,
    id: null,
  });
  const [rowError, setRowError] = useState<{ id: string; message: string } | null>(null);
  // Stable on purpose: the shared Drawer refocuses whenever onClose changes.
  const closeWizard = useCallback(() => setWizard({ open: false, id: null }), []);
  const [typeName, setTypeName] = useState("");
  const [noDecline, setNoDecline] = useState(false);
  const [typeError, setTypeError] = useState<string | null>(null);

  const templatesQuery = useQuery({
    queryKey: ["performance", "templates"],
    queryFn: listAppraisalTemplates,
  });
  const typesQuery = useQuery({
    queryKey: ["performance", "multi-rater-types"],
    queryFn: listMultiRaterTypes,
    enabled: tab === "rater_types",
  });

  const refresh = () => qc.invalidateQueries({ queryKey: ["performance", "templates"] });
  const dupMut = useMutation({
    mutationFn: duplicateAppraisalTemplate,
    onSuccess: refresh,
    onError: (err, id) => setRowError({ id, message: parseApiError(err).message }),
  });
  const delMut = useMutation({
    mutationFn: deleteAppraisalTemplate,
    onSuccess: refresh,
    onError: (err, id) => setRowError({ id, message: parseApiError(err).message }),
  });
  const addTypeMut = useMutation({
    mutationFn: () => createMultiRaterType({ name: typeName, disable_decline_rating: noDecline }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["performance", "multi-rater-types"] });
      setTypeName("");
      setNoDecline(false);
      setTypeError(null);
    },
    onError: (err) => setTypeError(parseApiError(err).message),
  });

  const columns: DataTableColumn<AppraisalTemplate>[] = [
    {
      key: "name",
      header: "Template",
      render: (t) => (
        <button
          type="button"
          className="font-semibold text-primary bg-transparent border-0 p-0 cursor-pointer"
          onClick={() => setWizard({ open: true, id: t.id })}
        >
          {t.name}
        </button>
      ),
    },
    { key: "reviews", header: "Review types", render: reviewTypes },
    {
      key: "cycles",
      header: "Cycles",
      // Rule A6: a count opens what it counts.
      render: (t) =>
        t.cycle_count > 0 ? (
          <Link
            to={`/performance/appraisal-cycles?template_id=${t.id}`}
            aria-label={`${t.cycle_count} cycle(s) use ${t.name}`}
          >
            {t.cycle_count}
          </Link>
        ) : (
          "0"
        ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (t) => (
        <div className="flex flex-col gap-1">
          <div className="flex gap-2">
            <Can {...CONFIGURE}>
              <Button size="sm" variant="secondary" onClick={() => dupMut.mutate(t.id)}>
                Duplicate
              </Button>
              {t.cycle_count === 0 ? (
                <Button size="sm" variant="secondary" onClick={() => delMut.mutate(t.id)}>
                  Delete
                </Button>
              ) : null}
            </Can>
          </div>
          {rowError?.id === t.id ? (
            <p role="alert" className="text-caption text-danger m-0">
              {rowError.message}
            </p>
          ) : null}
        </div>
      ),
    },
  ];

  const templates = templatesQuery.data ?? [];
  const list = useListView({
    entity: "appraisal_templates",
    columns,
    rows: templatesQuery.data,
    rowKey: (t: AppraisalTemplate) => t.id,
  });
  const raterTypes = typesQuery.data ?? [];

  return (
    <PageShell>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div role="tablist" aria-label="Appraisal setup" className="flex gap-2">
          <Button
            role="tab"
            aria-selected={tab === "templates"}
            variant={tab === "templates" ? "primary" : "secondary"}
            onClick={() => setTab("templates")}
          >
            Templates
          </Button>
          <Button
            role="tab"
            aria-selected={tab === "rater_types"}
            variant={tab === "rater_types" ? "primary" : "secondary"}
            onClick={() => setTab("rater_types")}
          >
            Multi-rater types
          </Button>
        </div>
        {tab === "templates" ? (
          <Can {...CONFIGURE}>
            <Button variant="primary" onClick={() => setWizard({ open: true, id: null })}>
              New template
            </Button>
          </Can>
        ) : null}
      </div>

      {tab === "templates" ? (
        <Card>
          <ListHeader list={list} />
          {templatesQuery.isLoading ? (
            <p role="status">Loading templates…</p>
          ) : templatesQuery.isError ? (
            <p role="alert">{parseApiError(templatesQuery.error).message}</p>
          ) : templates.length === 0 ? (
            <EmptyState title="No templates yet" description="No appraisal template has been created." />
          ) : (
            <DataTable<AppraisalTemplate>
              columns={list.columns}
              rows={list.rows}
              rowKey={(t) => t.id}
              layout={list.layout}
              onResize={list.setWidth}
            />
          )}
        </Card>
      ) : (
        <Card>
          <div className="flex flex-col gap-4">
            <Can {...CONFIGURE}>
              <div className="flex flex-wrap gap-3 items-end">
                <div className="flex flex-col gap-1">
                  <label htmlFor="rater-type-name" className="text-label">
                    New rater type
                  </label>
                  <input
                    id="rater-type-name"
                    type="text"
                    value={typeName}
                    onChange={(e) => setTypeName(e.target.value)}
                    className="rounded-md border border-border bg-surface px-3 py-2 text-body"
                  />
                  {typeError ? (
                    <p role="alert" className="text-caption text-danger m-0">
                      {typeError}
                    </p>
                  ) : null}
                </div>
                <Toggle checked={noDecline} onChange={setNoDecline} label="Raters cannot decline" />
                <Button variant="primary" onClick={() => addTypeMut.mutate()} disabled={!typeName.trim()}>
                  Add type
                </Button>
              </div>
            </Can>
            <ul aria-label="Multi-rater types" className="flex flex-col gap-2 m-0 p-0 list-none">
              {raterTypes.map((rt) => (
                <li
                  key={rt.id}
                  className="flex items-center justify-between p-3 rounded-md border border-border"
                >
                  <span className="font-medium text-text-primary">{rt.name}</span>
                  <span className="text-xs text-text-secondary">
                    {rt.disable_decline_rating ? "Cannot decline" : "Can decline"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      )}

      <TemplateWizard
        open={wizard.open}
        templateId={wizard.id}
        onClose={closeWizard}
      />
    </PageShell>
  );
}
