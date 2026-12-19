import { Avatar } from "./Avatar";
import type { ChatPerson } from "../api";

/**
 * The list offered after typing "@". Candidates are the conversation's other members,
 * who are already inside the caller's directory reach (the server checked that when the
 * chat was started, and refuses a mention of anyone outside the conversation).
 */
export function MentionPicker({
  query,
  candidates,
  active,
  onPick,
}: {
  query: string;
  candidates: ChatPerson[];
  active: number;
  onPick: (person: ChatPerson) => void;
}) {
  const shown = mentionMatches(query, candidates);
  if (shown.length === 0) return null;
  return (
    <ul
      role="listbox"
      aria-label="Mention someone"
      className="absolute bottom-full left-0 mb-2 w-64 rounded-card border border-border bg-surface shadow-card py-1 z-10"
    >
      {shown.map((p, i) => (
        <li key={p.employee_id} role="option" aria-selected={i === active}>
          <button
            type="button"
            onMouseDown={(e) => {
              e.preventDefault();
              onPick(p);
            }}
            className={`w-full flex items-center gap-2 px-3 py-1.5 text-left text-body ${
              i === active ? "bg-accent-bg text-accent" : "text-text-primary hover:bg-surface-subtle"
            }`}
          >
            <Avatar name={p.name} url={p.avatar_url} seed={p.employee_id} size="sm" />
            {p.name}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function mentionMatches(query: string, candidates: ChatPerson[]): ChatPerson[] {
  const q = query.toLowerCase();
  return candidates.filter((p) => p.name.toLowerCase().includes(q)).slice(0, 8);
}
