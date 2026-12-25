import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Card } from "../../../shared/ui";
import { createCandidate } from "../api";
import { CandidateForm } from "../components/CandidateForm";
import { OnboardingNav } from "../components/OnboardingNav";

/** Package 21 (O4): add a candidate (POST /onboarding/candidates). On save the record
 * opens, where the invite, documents and tasks are. */
export function NewCandidatePage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  return (
    <div className="flex flex-col gap-4">
      <OnboardingNav />
      <Card title="New candidate" description="Someone who has accepted an offer and is not yet an employee.">
        <CandidateForm
          submitLabel="Add candidate"
          onCancel={() => navigate("/employees/onboarding")}
          onSubmit={async (input) => {
            const created = await createCandidate(input);
            await queryClient.invalidateQueries({ queryKey: ["onboarding"] });
            navigate(`/employees/onboarding/${created.id}`);
          }}
        />
      </Card>
    </div>
  );
}
