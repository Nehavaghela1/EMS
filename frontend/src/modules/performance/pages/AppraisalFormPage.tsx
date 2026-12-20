import { useCallback, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { EmptyState, PageHeader, PageShell } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { openForm, requestExtension, type AppraisalForm, type FormType } from "../api/cycleRun";
import { ManagerReviewForm } from "../components/cycleRun/ManagerReviewForm";
import { MultiRaterForm } from "../components/cycleRun/MultiRaterForm";
import { SelfAppraisalForm } from "../components/cycleRun/SelfAppraisalForm";

const TITLES: Record<FormType, string> = {
  self: "Self appraisal",
  multi_rater: "Multi-rater feedback",
  manager: "Manager review",
};

/** Opens one review form. The three forms are three different screens (Part C), chosen by
 * type; who may open which is decided by the server, which answers 404 otherwise. */
export function AppraisalFormPage() {
  const { cycleId = "", formType = "self", employeeId = "" } = useParams();
  const [search] = useSearchParams();
  const level = Number(search.get("level") ?? "0");
  const type = (["self", "multi_rater", "manager"].includes(formType) ? formType : "self") as FormType;
  const [form, setForm] = useState<AppraisalForm | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setForm(await openForm(cycleId, type, employeeId, level));
      setError(null);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setLoading(false);
    }
  }, [cycleId, type, employeeId, level]);

  useEffect(() => {
    void load();
  }, [load]);

  const askExtension = async () => {
    try {
      await requestExtension(cycleId);
      setNotice("Extension requested. Your admin will see it on the cycle monitor.");
    } catch (err) {
      setError(parseApiError(err).message);
    }
  };

  return (
    <PageShell>
      <PageHeader
        title={TITLES[type]}
        actions={
          <Link to="/performance/my-reviews" className="text-body text-accent">
            Back to my reviews
          </Link>
        }
      />
      {loading && !form && <p className="text-body text-text-secondary">Loading the form…</p>}
      {error && !form && <EmptyState title="This form is not available" description={error} />}
      {notice && (
        <p role="status" className="m-0 mb-4 rounded-card bg-success-bg px-4 py-3 text-body text-success">
          {notice}
        </p>
      )}
      {form && type === "self" && (
        <SelfAppraisalForm form={form} onSaved={setForm} onRequestExtension={() => void askExtension()} />
      )}
      {form && type === "multi_rater" && <MultiRaterForm form={form} onSaved={setForm} />}
      {form && type === "manager" && <ManagerReviewForm form={form} onSaved={setForm} />}
    </PageShell>
  );
}
