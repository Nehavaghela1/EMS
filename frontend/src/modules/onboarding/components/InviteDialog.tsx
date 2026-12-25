import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Drawer, FormRow, Select } from "../../../shared/ui";
import { DateInput } from "../../../shared/components/DateInput";
import { parseApiError } from "../../../shared/api/errors";
import {
  INVITE_TIMING_LABELS,
  getOnboardingConfig,
  inviteCandidates,
  listInviteTemplates,
  type InviteBatchResult,
  type InviteTiming,
} from "../api";

/**
 * Package 21 (O9, O11, O14): the one invite flow, for a bulk selection and for a single
 * re-invite alike. It sends exactly the candidates it is given (the bulk bar hands over
 * the selected rows the current filter shows, O10), with the timing and template chosen
 * here, and hands the server's per-row result back (O12).
 */

const TIMINGS = Object.keys(INVITE_TIMING_LABELS) as InviteTiming[];

function isTiming(value: string | undefined): value is InviteTiming {
  return value !== undefined && (TIMINGS as string[]).includes(value);
}

export interface InviteTarget {
  id: string;
  full_name: string;
}

export interface InviteDialogProps {
  candidates: InviteTarget[];
  onClose: () => void;
  onDone: (result: InviteBatchResult) => void;
}

export function InviteDialog({ candidates, onClose, onDone }: InviteDialogProps) {
  const config = useQuery({ queryKey: ["onboarding", "config"], queryFn: getOnboardingConfig });
  const templates = useQuery({ queryKey: ["onboarding", "invite-templates"], queryFn: listInviteTemplates });
  const [chosenTiming, setTiming] = useState<InviteTiming | null>(null);
  const [sendOn, setSendOn] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const companyDefault = config.data?.default_invite_timing;
  const timing: InviteTiming = chosenTiming ?? (isTiming(companyDefault) ? companyDefault : "now");
  const count = candidates.length;
  const noun = count === 1 ? "candidate" : "candidates";

  async function send() {
    setError(null);
    if (timing === "on_date" && !sendOn) {
      setError("Choose the date the invite goes.");
      return;
    }
    setBusy(true);
    try {
      const result = await inviteCandidates({
        candidate_ids: candidates.map((c) => c.id),
        timing,
        send_on: timing === "on_date" ? sendOn : null,
        template_id: templateId || null,
      });
      onDone(result);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer
      open
      onClose={onClose}
      title={`Invite ${count} ${noun}`}
      description={count === 1 ? candidates[0].full_name : undefined}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => void send()} disabled={busy}>
            {busy ? "Sending…" : `Send to ${count} ${noun}`}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-2">
        <FormRow label="When" htmlFor="invite-timing">
          <Select id="invite-timing" value={timing} onChange={(e) => setTiming(e.target.value as InviteTiming)}>
            {TIMINGS.map((t) => (
              <option key={t} value={t}>
                {INVITE_TIMING_LABELS[t]}
              </option>
            ))}
          </Select>
        </FormRow>
        {timing === "on_date" && (
          <FormRow label="Send on" htmlFor="invite-send-on" required>
            <DateInput id="invite-send-on" value={sendOn} onChange={(e) => setSendOn(e.target.value)} />
          </FormRow>
        )}
        <FormRow
          label="Template"
          htmlFor="invite-template"
          helpText="Left as is, each candidate gets the template their department, location or employment type is set to."
        >
          <Select id="invite-template" value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
            <option value="">Each candidate's own template</option>
            {(templates.data?.templates ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
                {t.is_default ? " (default)" : ""}
              </option>
            ))}
          </Select>
        </FormRow>
        {error && (
          <p role="alert" className="m-0 text-caption text-danger">
            {error}
          </p>
        )}
      </div>
    </Drawer>
  );
}
