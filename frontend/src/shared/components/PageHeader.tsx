import type { ReactNode } from "react";

interface Props {
  /** Leave out when the navbar or sub-navbar already names the page (Rule A2): the
   * header then draws only its action, never a heading that repeats the nav. */
  title?: string;
  breadcrumb?: string;
  action?: ReactNode;
  className?: string;
}

export function PageHeader({ title, breadcrumb, action, className }: Props) {
  if (!title && !action) return null;
  return (
    <div className={`page-header row-between page-header-responsive ${className || ""}`.trim()}>
      {title ? (
        <div>
          {breadcrumb && <div className="breadcrumb">{breadcrumb}</div>}
          <h1>{title}</h1>
        </div>
      ) : (
        <div />
      )}
      {action}
    </div>
  );
}
