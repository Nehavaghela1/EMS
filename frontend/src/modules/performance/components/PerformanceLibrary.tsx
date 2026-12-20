import { useEffect, useState } from "react";
import { apiClient } from "../../../app/api-client";
import { Button, Card, PageHeader } from "../../../shared/ui";

export type LibraryKind = "kra" | "skill" | "competency";

export interface LibraryItem {
  id: string;
  kind: LibraryKind;
  name: string;
  description: string | null;
  weightage: string;
  is_active: boolean;
}

const LABELS: Record<LibraryKind, { title: string; itemLabel: string }> = {
  kra: { title: "KRA library", itemLabel: "KRA" },
  skill: { title: "Skill set library", itemLabel: "Skill" },
  competency: { title: "Competency library", itemLabel: "Competency" },
};

/**
 * Package 12 Part E: One shared library component used for KRA, Skill Set, and Competency.
 */
export function PerformanceLibrary({ kind }: { kind: LibraryKind }) {
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);

  const meta = LABELS[kind];

  async function load() {
    const res = await apiClient.get<LibraryItem[]>(`/performance/libraries/${kind}`);
    setItems(res.data);
  }

  useEffect(() => {
    void load();
  }, [kind]);

  async function handleAdd() {
    if (!name.trim()) return;
    setBusy(true);
    try {
      await apiClient.post(`/performance/libraries/${kind}`, {
        name: name.trim(),
        description: description.trim() || null,
      });
      setName("");
      setDescription("");
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader title={meta.title} />
      <Card className="space-y-3 p-4">
        <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
          <input
            aria-label={`${meta.itemLabel} name`}
            className="rounded border px-3 py-2 text-sm"
            placeholder={`${meta.itemLabel} name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <input
            aria-label={`${meta.itemLabel} description`}
            className="rounded border px-3 py-2 text-sm"
            placeholder="Description (optional)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <Button disabled={busy || !name.trim()} onClick={() => void handleAdd()}>
            Add {meta.itemLabel}
          </Button>
        </div>
      </Card>
      <Card className="p-4">
        <ul className="divide-y">
          {items.map((item) => (
            <li key={item.id} className="py-2">
              <div className="font-medium">{item.name}</div>
              {item.description && (
                <div className="text-sm text-text-secondary">{item.description}</div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
