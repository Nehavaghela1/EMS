import type { ReactNode } from "react";

export interface EmptyStateProps {
  title: string;
  description?: string;
  action?: ReactNode;
}

export function EmptyState({ title, description, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-8 px-4 border border-dashed border-border rounded-card bg-surface-subtle gap-2">
      <p className="text-body font-medium text-text-primary m-0">{title}</p>
      {description ? (
        <p className="text-caption text-text-muted m-0 max-w-md">
          {description}
        </p>
      ) : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}
