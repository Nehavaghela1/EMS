import { useQuery } from "@tanstack/react-query";
import { Card, EmptyState, PageShell } from "../../../shared/ui";
import { formatDate } from "../../../shared/utils/date";
import { parseApiError } from "../../../shared/api/errors";
import { EVALUATION_METHODS, fetchMyAppraisal } from "../templateApi";

const METHOD_LABEL = Object.fromEntries(EVALUATION_METHODS.map((m) => [m.id, m.label]));

export function MyAppraisalPage() {
  const query = useQuery({
    queryKey: ["performance", "my-appraisal"],
    queryFn: fetchMyAppraisal,
  });

  const data = query.data;

  return (
    <PageShell>
      {/* The navbar names this page (Rule A2): no page heading. */}
      <Card>
        {query.isLoading ? (
          <p role="status">Loading your appraisal…</p>
        ) : query.isError ? (
          <p role="alert">{parseApiError(query.error).message}</p>
        ) : !data || !data.cycle_id ? (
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
                  Self-review deadline: {formatDate(data.self_review_deadline)}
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

            {data.sections.length > 0 ? (
              <div className="border-t border-border pt-3">
                <h3 className="text-sm font-semibold text-text-primary mb-2">What you will rate</h3>
                <ul className="m-0 pl-4 text-xs">
                  {data.sections.map((s) => (
                    <li key={s.id}>
                      {METHOD_LABEL[s.method] ?? s.method}
                      {s.has_ratings ? (s.ratings_mandatory ? ": rating required" : ": rating optional") : ""}
                      {s.has_comments ? (s.comments_mandatory ? ", comment required" : ", comment optional") : ""}
                    </li>
                  ))}
                </ul>
                {data.sections.find((s) => s.guideline_document_url) ? (
                  <a href={data.sections.find((s) => s.guideline_document_url)?.guideline_document_url ?? undefined}>
                    Open the guideline document
                  </a>
                ) : null}
              </div>
            ) : null}

            {data.show_rating_guideline && data.rating_guideline && data.rating_guideline.length > 0 ? (
              <div className="border-t border-border pt-3">
                <h3 className="text-sm font-semibold text-text-primary mb-2">Rating guideline</h3>
                <ul aria-label="Rating guideline" className="m-0 pl-4 text-xs">
                  {data.rating_guideline.map((b) => (
                    <li key={b.id}>
                      {b.name}: {b.min_score} to {b.max_score}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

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
