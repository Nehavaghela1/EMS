import { useQuery } from "@tanstack/react-query";
import { Card, EmptyState } from "../../../shared/ui";
import { fetchCelebrations, type CelebrationItem } from "../../hr/api";

export function CelebrationsCard() {
  const { data = [], isLoading } = useQuery<CelebrationItem[]>({
    queryKey: ["celebrations", 7],
    queryFn: () => fetchCelebrations(7),
  });

  return (
    <Card title="Celebrations" description="Upcoming birthdays and work anniversaries in the next 7 days.">
      {isLoading ? (
        <p className="text-body text-text-muted m-0">Loading celebrations…</p>
      ) : data.length === 0 ? (
        <EmptyState
          title="No upcoming celebrations"
          description="Birthdays and work anniversaries in the next 7 days will appear here."
        />
      ) : (
        <ul className="flex flex-col gap-2 list-none p-0 m-0">
          {data.map((item) => (
            <li
              key={`${item.employee_id}-${item.kind}-${item.date}`}
              className="flex items-center justify-between py-2 border-b border-border last:border-b-0"
            >
              <div className="flex flex-col">
                <span className="text-body font-medium text-text-primary">{item.full_name}</span>
                <span className="text-caption text-text-muted">
                  {item.kind === "birthday"
                    ? "Birthday"
                    : item.years
                      ? `${item.years}-year work anniversary`
                      : "Work anniversary"}
                </span>
              </div>
              <span className="text-caption text-text-secondary">{item.date}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
