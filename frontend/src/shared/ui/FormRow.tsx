import type { ReactNode } from "react";

export interface FormRowProps {
  label: string;
  htmlFor?: string;
  helpText?: string;
  error?: string;
  required?: boolean;
  children: ReactNode;
}

export function FormRow({
  label,
  htmlFor,
  helpText,
  error,
  required,
  children,
}: FormRowProps) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-4 py-2">
      <label
        htmlFor={htmlFor}
        className="sm:w-48 sm:shrink-0 text-label font-medium text-text-secondary sm:pt-2"
      >
        {label}
        {required ? <span className="text-danger ml-1">*</span> : null}
      </label>
      <div className="flex-1 min-w-0 flex flex-col gap-1">
        {children}
        {helpText ? (
          <p className="text-caption text-text-muted m-0">{helpText}</p>
        ) : null}
        {error ? (
          <p className="text-caption text-danger m-0" role="alert">
            {error}
          </p>
        ) : null}
      </div>
    </div>
  );
}
