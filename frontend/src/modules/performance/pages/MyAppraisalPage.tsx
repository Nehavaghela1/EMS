import { useQuery } from "@tanstack/react-query";
import { Card, EmptyState, PageHeader, PageShell } from "../../../shared/ui";
import { fetchMyAppraisal } from "../templateApi";

export function MyAppraisalPage() {
  const query = useQuery({
    queryKey: ["performance", "my-appraisal"],
    queryFn: fetchMyAppraisal,
  });

  const data = query.data;

  return (
    <PageShell>
      <PageHeader
        title="My Appraisal"
        description="Your active appraisal cycle, review sections, and deadlines."
      />

      <Card>
        {!data || !data.cycle_id ? (
          <EmptyState
            title="No active appraisal cycle"
            description="You have no active appraisal cycle assigned right now."
          />
        ) : (
          <div className="flex flex-col gap-4">
            <div>
              <h2 className="text-lg font-bold text-text-primary m-0">{data.cycle_name}</h2>
              {data.self_review_deadline && (
                <p className="text-xs text-text-secondary mt-1">
                  Self-review deadline: {data.self_review_deadline}
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-2 text-xs">
              {data.includes_self_review && (
                <span className="px-2 py-1 rounded bg-surface-muted border border-border">
                  Self Review
                </span>
              )}
              {data.includes_multi_rater && (
                <span className="px-2 py-1 rounded bg-surface-muted border border-border">
                  Multi-Rater
                </span>
              )}
              {data.includes_manager_review && (
                <span className="px-2 py-1 rounded bg-surface-muted border border-border">
                  Manager Review
                </span>
              )}
            </div>

            {data.multi_raters && (
              <div className="border-t border-border pt-3">
                <h3 className="text-sm font-semibold text-text-primary mb-2">Multi-Rater Status</h3>
                <p className="text-xs text-text-secondary">
                  {data.multi_raters.length} rater(s) assigned.
                </p>
              </div>
            )}
          </div>
        )}
      </Card>
    </PageShell>
  );
}
