/** A change with its sign spelled out; red when down, green when up (never colour alone). */
export function Signed({ value, suffix = "", format }: { value: string; suffix?: string; format?: (v: string) => string }) {
  const n = Number(value);
  const shown = format ? format(value) : value;
  if (n > 0) return <span className="font-semibold text-success">▲ +{shown}{suffix}</span>;
  if (n < 0) return <span className="font-semibold text-danger">▼ {shown}{suffix}</span>;
  return <span className="text-text-muted">{shown}{suffix}</span>;
}
