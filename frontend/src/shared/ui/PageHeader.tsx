import type { ReactNode } from "react";

export interface PageHeaderProps {
  /** Leave out when the navbar or sub-navbar already names the page (Rule A2): the
   * header then draws only its actions, never a heading that repeats the nav. */
  title?: string;
  description?: string;
  actions?: ReactNode;
}

export function PageHeader({ title, description, actions }: PageHeaderProps) {
  if (!title && !description && !actions) return null;
  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex flex-col gap-1 min-w-0">
        {title ? (
          <h1 className="text-page-title font-semibold text-text-primary m-0">
            {title}
          </h1>
        ) : null}
        {description ? (
          <p className="text-body text-text-muted m-0">{description}</p>
        ) : null}
      </div>
      {actions ? (
        <div className="flex items-center gap-2 shrink-0">{actions}</div>
      ) : null}
    </div>
  );
}
