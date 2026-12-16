import { useState } from "react";
import { Card, Toggle } from "../../../shared/ui";
import { updateMyPrivacy } from "../api";

export interface MyPrivacyCardProps {
  initialBirthday?: boolean;
  initialAnniversary?: boolean;
}

export function MyPrivacyCard({
  initialBirthday = true,
  initialAnniversary = true,
}: MyPrivacyCardProps) {
  const [shareBirthday, setShareBirthday] = useState(initialBirthday);
  const [shareAnniversary, setShareAnniversary] = useState(initialAnniversary);
  const [saving, setSaving] = useState(false);

  async function toggleBirthday(next: boolean) {
    setShareBirthday(next);
    setSaving(true);
    try {
      await updateMyPrivacy({ share_birthday: next });
    } finally {
      setSaving(false);
    }
  }

  async function toggleAnniversary(next: boolean) {
    setShareAnniversary(next);
    setSaving(true);
    try {
      await updateMyPrivacy({ share_anniversary: next });
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card title="Celebrations privacy" description="Choose whether your birthday and work anniversary appear on the company dashboard.">
      <div className="flex flex-col gap-3">
        <Toggle
          checked={shareBirthday}
          onChange={toggleBirthday}
          disabled={saving}
          label="Show my birthday in Celebrations"
        />
        <Toggle
          checked={shareAnniversary}
          onChange={toggleAnniversary}
          disabled={saving}
          label="Show my work anniversary in Celebrations"
        />
      </div>
    </Card>
  );
}
