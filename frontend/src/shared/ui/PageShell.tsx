import type { ReactNode } from "react";

export interface PageShellProps {
  children: ReactNode;
  className?: string;
}

export function PageShell({ children, className = "" }: PageShellProps) {
  return (
    <div className={`p-6 flex flex-col gap-6 max-w-full ${className}`.trim()}>
      {children}
    </div>
  );
}
