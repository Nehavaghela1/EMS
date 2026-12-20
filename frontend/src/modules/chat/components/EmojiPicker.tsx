import { useEffect, useRef, useState } from "react";
import { EMOJI_GROUPS, SKIN_TONES, searchEmoji, withTone, type EmojiEntry } from "../emoji";

const TONE_KEY = "ems.chat.skinTone";

function savedTone(): string {
  try {
    return localStorage.getItem(TONE_KEY) ?? "default";
  } catch {
    return "default";
  }
}

/**
 * 9A G4: emoji picker. Tabs by group, a name search, and a skin tone remembered on this
 * device (a display preference, not account data). Escape closes it.
 */
export function EmojiPicker({ onPick, onClose }: { onPick: (emoji: string) => void; onClose: () => void }) {
  const [group, setGroup] = useState(EMOJI_GROUPS[0].id);
  const [query, setQuery] = useState("");
  const [tone, setTone] = useState(savedTone);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => {
    search.current?.focus();
  }, []);

  const modifier = SKIN_TONES.find((t) => t.id === tone)?.modifier ?? "";
  const shown: EmojiEntry[] = query.trim()
    ? searchEmoji(query)
    : (EMOJI_GROUPS.find((g) => g.id === group)?.items ?? []);

  const chooseTone = (id: string) => {
    setTone(id);
    try {
      localStorage.setItem(TONE_KEY, id);
    } catch {
      /* private mode: keep it for this session only */
    }
  };

  return (
    <div
      role="dialog"
      aria-label="Emoji picker"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
        }
      }}
      className="absolute bottom-full left-0 z-10 mb-2 flex w-80 flex-col gap-2 rounded-card border border-border bg-surface p-2 shadow-card"
    >
      <input
        ref={search}
        type="search"
        aria-label="Search emoji"
        placeholder="Search emoji"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        className="w-full rounded-control border border-border bg-surface-subtle px-2 py-1 text-body"
      />
      {!query.trim() && (
        <div role="tablist" aria-label="Emoji groups" className="flex gap-1">
          {EMOJI_GROUPS.map((g) => (
            <button
              key={g.id}
              type="button"
              role="tab"
              aria-selected={g.id === group}
              onClick={() => setGroup(g.id)}
              className={`rounded-control px-2 py-0.5 text-caption ${
                g.id === group ? "bg-accent-bg text-accent" : "text-text-secondary hover:bg-surface-subtle"
              }`}
            >
              {g.label}
            </button>
          ))}
        </div>
      )}
      <div role="grid" aria-label="Emoji" className="grid max-h-48 grid-cols-8 gap-1 overflow-y-auto">
        {shown.map((it) => {
          const ch = withTone(it, modifier);
          return (
            <button
              key={it.name}
              type="button"
              aria-label={it.name}
              title={it.name}
              onClick={() => onPick(ch)}
              className="h-8 w-8 rounded-control text-section hover:bg-surface-subtle"
            >
              {ch}
            </button>
          );
        })}
        {shown.length === 0 && <p className="col-span-8 m-0 p-2 text-caption text-text-muted">No emoji match.</p>}
      </div>
      <label className="flex items-center gap-2 text-caption text-text-secondary">
        Skin tone
        <select
          aria-label="Skin tone"
          value={tone}
          onChange={(e) => chooseTone(e.target.value)}
          className="rounded-control border border-border bg-surface px-1 py-0.5 text-caption"
        >
          {SKIN_TONES.map((t) => (
            <option key={t.id} value={t.id}>
              {t.label}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
