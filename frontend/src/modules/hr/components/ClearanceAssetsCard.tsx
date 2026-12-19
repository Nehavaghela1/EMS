import { useQuery } from "@tanstack/react-query";
import { useCan } from "../../../app/useCan";
import { listEmployeeAssets } from "../assetApi";

/**
 * Package 6: exit clearance lists every asset still with the leaver. IT clearance cannot be
 * signed off (the server refuses it) until each one is returned or its recovery waived.
 * Hidden when nothing is outstanding.
 */
export function ClearanceAssetsCard({ employeeId }: { employeeId: string }) {
  const canSee = useCan("hr.employees", "view", "team");
  const open = useQuery({
    queryKey: ["assets", "employee", employeeId, "open"],
    queryFn: () => listEmployeeAssets(employeeId, true),
    enabled: canSee,
  });
  const rows = open.data ?? [];
  if (rows.length === 0) return null;
  return (
    <section aria-labelledby="clearance-assets" className="mt-3">
      <h5 id="clearance-assets" style={{ fontSize: "0.85rem", margin: "0 0 0.5rem" }}>
        Assets still with the employee
      </h5>
      <p className="text-xs text-muted" style={{ margin: "0 0 0.5rem" }}>
        IT clearance waits until each one is returned or its recovery is waived.
      </p>
      <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.85rem" }}>
        {rows.map((a) => (
          <li key={a.id}>
            {a.asset_code} {a.asset_name} — since {a.assigned_on}
          </li>
        ))}
      </ul>
    </section>
  );
}
