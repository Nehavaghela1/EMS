import { useId, type ReactNode } from "react";

export interface CardProps {
  title?: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function Card({
  title,
  description,
  actions,
  children,
  className = "",
}: CardProps) {
  const headingId = useId();
  return (
    <section
      aria-labelledby={title ? headingId : undefined}
      className={`bg-surface border border-border rounded-card p-6 shadow-card flex flex-col gap-4 ${className}`.trim()}
    >
      {title || description || actions ? (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex flex-col gap-1 min-w-0">
            {title ? (
              <h2 id={headingId} className="text-section font-semibold text-text-primary m-0">
                {title}
              </h2>
            ) : null}
            {description ? (
              <p className="text-caption text-text-muted m-0">{description}</p>
            ) : null}
          </div>
          {actions ? (
            <div className="flex items-center gap-2 shrink-0">{actions}</div>
          ) : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}
