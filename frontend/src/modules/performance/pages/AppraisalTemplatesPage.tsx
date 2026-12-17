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
  Toggle,
  type DataTableColumn,
} from "../../../shared/ui";
import {
  createAppraisalTemplate,
  createMultiRaterType,
  deleteAppraisalTemplate,
  duplicateAppraisalTemplate,
  listAppraisalTemplates,
  listMultiRaterTypes,
  type AppraisalTemplate,
} from "../templateApi";

const WIZARD_STEPS = [
  { id: 1, label: "1. Template Basics", ready: true },
  { id: 2, label: "2. Self Review", ready: true },
  { id: 3, label: "3. Multi-Rater", ready: true },
  { id: 4, label: "4. Manager Review", ready: true },
  { id: 5, label: "5. Ratings & Bands", ready: true },
  { id: 6, label: "6. Weights & Norm", ready: true },
  { id: 7, label: "7. Publish", ready: true },
];

export function AppraisalTemplatesPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"templates" | "rater_types">("templates");
  const [wizardOpen, setWizardOpen] = useState(false);
  const [step, setStep] = useState(1);

  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [incSelf, setIncSelf] = useState(true);
  const [incMr, setIncMr] = useState(false);
  const [incMgr, setIncMgr] = useState(true);
  const [weightsEnabled, setWeightsEnabled] = useState(false);
  const [publishMode, setPublishMode] = useState<"manual" | "automatic">("manual");
  const [allowFeedback, setAllowFeedback] = useState(false);

  const [typeName, setTypeName] = useState("");
  const [noDecline, setNoDecline] = useState(false);

  const templatesQuery = useQuery({
    queryKey: ["performance", "templates"],
    queryFn: listAppraisalTemplates,
  });

  const typesQuery = useQuery({
    queryKey: ["performance", "multi-rater-types"],
    queryFn: listMultiRaterTypes,
  });

  const createMut = useMutation({
    mutationFn: () =>
      createAppraisalTemplate({
        name,
        description: desc || null,
        includes_self_review: incSelf,
        includes_multi_rater: incMr,
        includes_manager_review: incMgr,
        weights_enabled: weightsEnabled,
        publish_mode: publishMode,
        allow_employee_feedback: allowFeedback,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["performance", "templates"] });
      setWizardOpen(false);
      setName("");
      setDesc("");
      setStep(1);
    },
  });

  const dupMut = useMutation({
    mutationFn: duplicateAppraisalTemplate,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["performance", "templates"] }),
  });

  const delMut = useMutation({
    mutationFn: deleteAppraisalTemplate,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["performance", "templates"] }),
  });

  const addTypeMut = useMutation({
    mutationFn: () =>
      createMultiRaterType({ name: typeName, disable_decline_rating: noDecline }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["performance", "multi-rater-types"] });
      setTypeName("");
      setNoDecline(false);
    },
  });

  const columns: DataTableColumn<AppraisalTemplate>[] = [
    { key: "name", header: "Template", render: (t) => <span className="font-semibold">{t.name}</span> },
    {
      key: "reviews",
      header: "Review Types",
      render: (t) =>
        [
          t.includes_self_review && "Self",
          t.includes_multi_rater && "Multi-Rater",
          t.includes_manager_review && "Manager",
        ]
          .filter(Boolean)
          .join(", "),
    },
    {
      key: "actions",
      header: "Actions",
      render: (t) => (
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" onClick={() => dupMut.mutate(t.id)}>
            Duplicate
          </Button>
          <Button size="sm" variant="secondary" onClick={() => delMut.mutate(t.id)}>
            Delete
          </Button>
        </div>
      ),
    },
  ];

  const templates = templatesQuery.data ?? [];
  const raterTypes = typesQuery.data ?? [];

  return (
    <PageShell>
      <PageHeader
        title="Appraisal Templates"
        description="Configure reusable appraisal templates and multi-rater types."
        actions={
          <Button variant="primary" onClick={() => setWizardOpen(true)}>
            New Template
          </Button>
        }
      />

      <div className="flex gap-2 mb-4">
        <Button
          variant={tab === "templates" ? "primary" : "secondary"}
          onClick={() => setTab("templates")}
        >
          Templates
        </Button>
        <Button
          variant={tab === "rater_types" ? "primary" : "secondary"}
          onClick={() => setTab("rater_types")}
        >
          Multi-Rater Types
        </Button>
      </div>

      {tab === "templates" ? (
        <Card>
          {templates.length === 0 ? (
            <EmptyState title="No templates yet" description="Create your first appraisal template." />
          ) : (
            <DataTable<AppraisalTemplate>
              columns={columns}
              rows={templates}
              rowKey={(t) => t.id}
            />
          )}
        </Card>
      ) : (
        <Card>
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap gap-3 items-end">
              <input
                type="text"
                placeholder="New rater type name..."
                value={typeName}
                onChange={(e) => setTypeName(e.target.value)}
                className="rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
              <Toggle
                checked={noDecline}
                onChange={setNoDecline}
                label="Disable decline"
              />
              <Button
                variant="primary"
                onClick={() => addTypeMut.mutate()}
                disabled={!typeName.trim()}
              >
                Add Type
              </Button>
            </div>
            <div className="flex flex-col gap-2">
              {raterTypes.map((rt) => (
                <div
                  key={rt.id}
                  className="flex items-center justify-between p-3 rounded-md border border-border"
                >
                  <span className="font-medium text-text-primary">{rt.name}</span>
                  <span className="text-xs text-text-secondary">
                    {rt.disable_decline_rating ? "Decline disabled" : "Decline allowed"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </Card>
      )}

      <Drawer open={wizardOpen} onClose={() => setWizardOpen(false)} title="Appraisal Template Wizard">
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-1 border-b border-border pb-3">
            {WIZARD_STEPS.map((s) => (
              <button
                key={s.id}
                type="button"
                disabled={!s.ready}
                onClick={() => s.ready && setStep(s.id)}
                className={`text-left text-xs px-2 py-1 rounded ${
                  step === s.id
                    ? "bg-primary-subtle text-primary font-semibold"
                    : s.ready
                    ? "text-text-primary hover:bg-surface-muted"
                    : "text-text-secondary opacity-60 cursor-not-allowed"
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          {step === 1 && (
            <div className="flex flex-col gap-3">
              <FormRow label="Template Name" required>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
                />
              </FormRow>
              <FormRow label="Description">
                <input
                  type="text"
                  value={desc}
                  onChange={(e) => setDesc(e.target.value)}
                  className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
                />
              </FormRow>
            </div>
          )}

          {step === 2 && (
            <Toggle checked={incSelf} onChange={setIncSelf} label="Include Self Review" />
          )}
          {step === 3 && (
            <Toggle checked={incMr} onChange={setIncMr} label="Include Multi-Rater (360)" />
          )}
          {step === 4 && (
            <Toggle checked={incMgr} onChange={setIncMgr} label="Include Manager Review" />
          )}
          {step === 5 && (
            <p className="text-xs text-text-secondary m-0">
              Rating bands and decimal precision are configured per template.
            </p>
          )}
          {step === 6 && (
            <Toggle
              checked={weightsEnabled}
              onChange={setWeightsEnabled}
              label="Enable weighted module scoring (must total 100%)"
            />
          )}
          {step === 7 && (
            <div className="flex flex-col gap-3">
              <Toggle
                checked={publishMode === "automatic"}
                onChange={(v) => setPublishMode(v ? "automatic" : "manual")}
                label="Automatic publish on cycle completion"
              />
              <Toggle
                checked={allowFeedback}
                onChange={setAllowFeedback}
                label="Allow employee feedback on published appraisal"
              />
            </div>
          )}

          <div className="flex justify-between pt-2">
            <Button
              variant="secondary"
              disabled={step <= 1}
              onClick={() => setStep((s) => Math.max(1, s - 1))}
            >
              Back
            </Button>
            {step < 7 ? (
              <Button variant="primary" onClick={() => setStep((s) => s + 1)}>
                Next
              </Button>
            ) : (
              <Button
                variant="primary"
                disabled={!name.trim() || createMut.isPending}
                onClick={() => createMut.mutate()}
              >
                Save Template
              </Button>
            )}
          </div>
        </div>
      </Drawer>
    </PageShell>
  );
}
