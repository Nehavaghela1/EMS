import { useEffect, useMemo, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { getOrgChart, type OrgChartPerson } from "../api";

/**
 * Org chart (package 1.10): who reports to whom, from the reporting manager on each
 * employee record. People with no (active) manager are at the top. A search narrows the
 * chart to the matching people and the chain above them.
 */

interface Node {
  person: OrgChartPerson;
  reports: Node[];
}

function buildTree(people: OrgChartPerson[]): Node[] {
  const nodes = new Map(people.map((p) => [p.id, { person: p, reports: [] as Node[] }]));
  const roots: Node[] = [];
  for (const node of nodes.values()) {
    const managerId = node.person.reporting_manager_id;
    const manager = managerId ? nodes.get(managerId) : undefined;
    if (manager) manager.reports.push(node);
    else roots.push(node);
  }
  return roots;
}

/** The ids to keep for a search: each match and everyone above it. */
function visibleIds(people: OrgChartPerson[], query: string): Set<string> | null {
  const q = query.trim().toLowerCase();
  if (!q) return null;
  const byId = new Map(people.map((p) => [p.id, p]));
  const keep = new Set<string>();
  for (const p of people) {
    const text = `${p.name} ${p.position ?? ""} ${p.department ?? ""}`.toLowerCase();
    if (!text.includes(q)) continue;
    let current: OrgChartPerson | undefined = p;
    while (current && !keep.has(current.id)) {
      keep.add(current.id);
      current = current.reporting_manager_id ? byId.get(current.reporting_manager_id) : undefined;
    }
  }
  return keep;
}

function Branch({ node, keep, depth }: { node: Node; keep: Set<string> | null; depth: number }) {
  const [open, setOpen] = useState(depth < 2);
  const reports = keep ? node.reports.filter((r) => keep.has(r.person.id)) : node.reports;
  const expanded = open || keep !== null;
  const { person } = node;
  return (
    <li>
      <div className="row" style={{ gap: 8, alignItems: "center", padding: "4px 0" }}>
        {reports.length > 0 ? (
          <button
            type="button"
            className="btn btn-link"
            aria-label={`${expanded ? "Hide" : "Show"} ${person.name}'s team`}
            aria-expanded={expanded}
            onClick={() => setOpen(!open)}
          >
            {expanded ? "▾" : "▸"}
          </button>
        ) : (
          <span style={{ width: 24, display: "inline-block" }} />
        )}
        <div>
          <strong>{person.name}</strong>
          <div className="text-sm">
            {[person.position, person.department].filter(Boolean).join(" · ")}
            {reports.length > 0 && ` · ${reports.length} direct report${reports.length === 1 ? "" : "s"}`}
          </div>
        </div>
      </div>
      {expanded && reports.length > 0 && (
        <ul style={{ listStyle: "none", paddingLeft: 24, borderLeft: "1px solid var(--color-border, #e2e8f0)" }}>
          {reports.map((r) => (
            <Branch key={r.person.id} node={r} keep={keep} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  );
}

export function OrgChartPage() {
  const [people, setPeople] = useState<OrgChartPerson[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    getOrgChart()
      .then(setPeople)
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  const roots = useMemo(() => (people ? buildTree(people) : []), [people]);
  const keep = useMemo(() => (people ? visibleIds(people, query) : null), [people, query]);
  const shownRoots = keep ? roots.filter((r) => keep.has(r.person.id)) : roots;

  return (
    <div className="stack">
      <PageHeader title="Org chart" />
      {error && <div className="alert alert-error">{error}</div>}
      <div className="field" style={{ maxWidth: 360 }}>
        <label htmlFor="org_search">Find a person</label>
        <input id="org_search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name, role or department" />
      </div>
      {people && (
        <div className="card">
          {shownRoots.length === 0 ? (
            <p>No one matches.</p>
          ) : (
            <ul aria-label="Org chart" style={{ listStyle: "none", paddingLeft: 0 }}>
              {shownRoots.map((r) => (
                <Branch key={r.person.id} node={r} keep={keep} depth={0} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
