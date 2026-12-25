import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { Card, FormRow, Select } from "../../../shared/ui";
import { getMyPrivacy, updateMyPrivacy, type PrivacyField, type PrivacyFieldChoice } from "../api";

const FIELD_NAMES: Record<PrivacyField, string> = {
  birthday: "Birthday",
  work_anniversary: "Work anniversary",
  mobile_number: "Mobile number",
};

/** What each audience means for me, in plain words. The audiences themselves come from
 * the server (`options`), so this screen never offers one the company does not allow. */
const WHO_SEES: Record<string, string> = {
  hidden: "Only you. Nobody else sees it, HR included.",
  hr: "Only HR and admins see it.",
  manager: "Your manager and HR see it.",
  department: "Your department sees it, with your manager and HR.",
  location: "Everyone at your work location sees it, with your department, manager and HR.",
  company: "Everyone in the company sees it.",
};

function PrivacyRow({ item }: { item: PrivacyFieldChoice }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (audience: string) => updateMyPrivacy({ [item.field]: audience }),
    onSuccess: (data) => {
      setError(null);
      queryClient.setQueryData(["me", "privacy"], data);
    },
    onError: (err) => setError(parseApiError(err).message),
  });
  const id = `privacy-${item.field}`;
  const name = FIELD_NAMES[item.field];

  if (item.options.length === 0) {
    return (
      <FormRow label={name} helpText="Your company sets this; you cannot change it.">
        <p className="text-body text-text-primary">{WHO_SEES[item.effective] ?? item.labels[item.effective]}</p>
      </FormRow>
    );
  }
  return (
    <FormRow label={name} htmlFor={id} helpText={WHO_SEES[item.effective]} error={error ?? undefined}>
      <Select
        id={id}
        value={item.effective}
        disabled={save.isPending}
        onChange={(e) => save.mutate(e.target.value)}
      >
        {item.options.map((audience) => (
          <option key={audience} value={audience}>
            {item.labels[audience] ?? audience}
          </option>
        ))}
      </Select>
    </FormRow>
  );
}

/** My own privacy: who sees my birthday, work anniversary and mobile number. */
export function MyPrivacyCard() {
  const privacy = useQuery({ queryKey: ["me", "privacy"], queryFn: getMyPrivacy });
  return (
    <Card
      title="Who sees my personal details"
      description="You can always keep a detail more private than your company requires, never less."
      className="mb-6"
    >
      {privacy.isLoading ? (
        <p className="text-body text-text-secondary">Loading your privacy choices…</p>
      ) : privacy.isError ? (
        <p role="alert" className="text-body text-danger">
          {parseApiError(privacy.error).message}
        </p>
      ) : !privacy.data || privacy.data.fields.length === 0 ? (
        <p className="text-body text-text-secondary">There are no privacy choices to make.</p>
      ) : (
        <div className="flex flex-col gap-4">
          {privacy.data.fields.map((item) => (
            <PrivacyRow key={item.field} item={item} />
          ))}
        </div>
      )}
    </Card>
  );
}
