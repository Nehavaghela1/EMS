/** A person's chat avatar: their employee profile photo, or coloured initials when they
 * have none (or keep it to themselves). Colours come from the design tokens only. */

const TONES = [
  "bg-accent-bg text-accent",
  "bg-success-bg text-success",
  "bg-warning-bg text-warning",
  "bg-info-bg text-info",
  "bg-danger-bg text-danger",
];

function tone(seed: string): string {
  let h = 0;
  for (let i = 0; i < seed.length; i += 1) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return TONES[h % TONES.length];
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

export function Avatar({
  name,
  url,
  seed,
  size = "md",
}: {
  name: string;
  url: string | null;
  seed: string;
  size?: "sm" | "md";
}) {
  const box = size === "sm" ? "w-7 h-7 text-caption" : "w-9 h-9 text-label";
  if (url) {
    return (
      <img
        src={url}
        alt={name}
        className={`${box} rounded-full object-cover shrink-0 border border-border`}
      />
    );
  }
  return (
    <span
      aria-label={name}
      role="img"
      className={`${box} ${tone(seed)} rounded-full shrink-0 inline-flex items-center justify-center font-semibold`}
    >
      {initials(name)}
    </span>
  );
}
