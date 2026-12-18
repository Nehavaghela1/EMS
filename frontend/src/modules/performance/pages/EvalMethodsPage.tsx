import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../../../app/api-client";
import { Button, Card, EmptyState, PageHeader, PageShell } from "../../../shared/ui";
import { useCan } from "../../../app/useCan";

export function EvalMethodsPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"kras" | "skills" | "competencies" | "nine_box">("kras");
  const [title, setTitle] = useState("");
  const canView = useCan("performance.cycles", "view", "company");
  const canConfigure = useCan("performance.cycles", "configure", "company");

  const krasQuery = useQuery({
    queryKey: ["performance", "kras"],
    queryFn: async () => (await apiClient.get("/api/v1/performance/kras")).data,
    enabled: canView,
  });
  const skillsQuery = useQuery({
    queryKey: ["performance", "skills"],
    queryFn: async () => (await apiClient.get("/api/v1/performance/skills")).data,
    enabled: canView,
  });
  const compQuery = useQuery({
    queryKey: ["performance", "competencies"],
    queryFn: async () => (await apiClient.get("/api/v1/performance/competencies")).data,
    enabled: canView,
  });
  const nineBoxQuery = useQuery({
    queryKey: ["performance", "nine-box"],
    queryFn: async () => (await apiClient.get("/api/v1/performance/nine-box")).data,
    enabled: canView,
  });

  const addMut = useMutation({
    mutationFn: async () => {
      if (tab === "kras") return apiClient.post("/api/v1/performance/kras", { title });
      if (tab === "skills") return apiClient.post("/api/v1/performance/skills", { name: title });
      return apiClient.post("/api/v1/performance/competencies", { name: title });
    },
    onSuccess: () => {
      setTitle("");
      qc.invalidateQueries({ queryKey: ["performance"] });
    },
  });

  return (
    <PageShell>
      <PageHeader
        title="Evaluation Methods & Nine-Box"
        description="Manage KRAs, Skill Sets, Competencies, and the 9-Box Matrix."
      />
      <div className="flex gap-2 mb-4">
        <Button variant={tab === "kras" ? "primary" : "secondary"} onClick={() => setTab("kras")}>KRAs</Button>
        <Button variant={tab === "skills" ? "primary" : "secondary"} onClick={() => setTab("skills")}>Skills</Button>
        <Button variant={tab === "competencies" ? "primary" : "secondary"} onClick={() => setTab("competencies")}>Competencies</Button>
        <Button variant={tab === "nine_box" ? "primary" : "secondary"} onClick={() => setTab("nine_box")}>Nine-Box</Button>
      </div>
      {canView && (
      <Card>
        {tab === "nine_box" ? (
          <div className="grid grid-cols-3 gap-3">
            {(nineBoxQuery.data?.boxes ?? []).map((b: { performance: string; potential: string; count: number }, idx: number) => (
              <div key={idx} className="p-4 rounded-md border border-border bg-surface-muted text-center">
                <div className="text-xs text-text-secondary">{b.performance} Perf × {b.potential} Pot</div>
                <div className="text-lg font-bold text-text-primary mt-1">{b.count}</div>
              </div>
            ))}
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            {canConfigure && (
            <div className="flex gap-2">
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={`Add ${tab}...`}
                className="flex-1 rounded-md border border-border bg-surface px-3 py-2 text-body"
              />
              <Button variant="primary" onClick={() => addMut.mutate()} disabled={!title.trim()}>Add</Button>
            </div>
            )}
            {(tab === "kras" ? krasQuery.data : tab === "skills" ? skillsQuery.data : compQuery.data)?.length ? (
              <div className="flex flex-col gap-2">
                {(tab === "kras" ? krasQuery.data : tab === "skills" ? skillsQuery.data : compQuery.data).map((item: { id: string; title?: string; name?: string }) => (
                  <div key={item.id} className="p-3 rounded-md border border-border">
                    {item.title || item.name}
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="Nothing configured yet" description={canConfigure ? "Add items above to get started." : undefined} />
            )}
          </div>
        )}
      </Card>
      )}
    </PageShell>
  );
}
