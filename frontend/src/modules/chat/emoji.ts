/**
 * 9A G3/G4: emoji helpers for chat. Text is handled as user-perceived characters
 * (grapheme clusters), never as UTF-16 units, so a skin-tone or joined emoji is
 * never cut in half.
 */

export interface EmojiEntry {
  char: string;
  name: string;
  /** A hand or person that accepts a skin-tone modifier. */
  tone?: boolean;
}

export interface EmojiGroup {
  id: string;
  label: string;
  items: EmojiEntry[];
}

export const SKIN_TONES: { id: string; label: string; modifier: string }[] = [
  { id: "default", label: "Default", modifier: "" },
  { id: "light", label: "Light", modifier: "\u{1F3FB}" },
  { id: "medium-light", label: "Medium-light", modifier: "\u{1F3FC}" },
  { id: "medium", label: "Medium", modifier: "\u{1F3FD}" },
  { id: "medium-dark", label: "Medium-dark", modifier: "\u{1F3FE}" },
  { id: "dark", label: "Dark", modifier: "\u{1F3FF}" },
];

const e = (char: string, name: string, tone = false): EmojiEntry => (tone ? { char, name, tone } : { char, name });

export const EMOJI_GROUPS: EmojiGroup[] = [
  {
    id: "smileys",
    label: "Smileys",
    items: [
      e("😀", "grinning"), e("😃", "smiley"), e("😄", "smile"), e("😁", "grin"), e("😆", "laughing"),
      e("😅", "sweat smile"), e("😂", "joy tears"), e("🙂", "slight smile"), e("😉", "wink"),
      e("😊", "blush"), e("😇", "innocent"), e("😍", "heart eyes"), e("🤩", "star struck"),
      e("😘", "kiss"), e("😋", "yum"), e("😎", "cool sunglasses"), e("🤔", "thinking"),
      e("🤨", "raised eyebrow"), e("😐", "neutral"), e("🙄", "eye roll"), e("😏", "smirk"),
      e("😴", "sleeping"), e("😌", "relieved"), e("😕", "confused"), e("😟", "worried"),
      e("😮", "surprised"), e("😢", "cry"), e("😭", "sob"), e("😤", "triumph"), e("😡", "angry"),
      e("🤯", "mind blown"), e("🥳", "party face"), e("🥺", "pleading"), e("🤗", "hug"),
      e("🤝", "handshake"), e("😷", "mask"),
    ],
  },
  {
    id: "gestures",
    label: "Gestures",
    items: [
      e("👍", "thumbs up", true), e("👎", "thumbs down", true), e("👏", "clap", true),
      e("🙌", "raised hands", true), e("👋", "wave", true), e("🙏", "thanks pray", true),
      e("💪", "strong", true), e("✌️", "victory"), e("👌", "ok hand", true), e("🤞", "fingers crossed", true),
      e("👉", "point right", true), e("👈", "point left", true), e("☝️", "point up"),
      e("✋", "raised hand", true), e("🤙", "call me", true), e("🫡", "salute"),
      e("🙋", "hand raised person", true), e("🤷", "shrug", true), e("🤦", "facepalm", true),
      e("🧑‍💻", "technologist", true),
    ],
  },
  {
    id: "symbols",
    label: "Symbols",
    items: [
      e("❤️", "red heart"), e("💙", "blue heart"), e("💚", "green heart"), e("💛", "yellow heart"),
      e("💯", "hundred"), e("✅", "check done"), e("❌", "cross no"), e("⚠️", "warning"),
      e("❓", "question"), e("❗", "exclamation"), e("⭐", "star"), e("✨", "sparkles"),
      e("🔥", "fire"), e("⚡", "zap"), e("🎯", "target"), e("🔔", "bell"), e("📌", "pin"),
      e("🆕", "new"), e("🔁", "repeat"), e("⏰", "alarm clock"),
    ],
  },
  {
    id: "work",
    label: "Work",
    items: [
      e("🚀", "rocket launch"), e("🎉", "party popper"), e("🏆", "trophy"), e("📅", "calendar"),
      e("📈", "chart up"), e("📉", "chart down"), e("📊", "bar chart"), e("📝", "memo"),
      e("📎", "paperclip"), e("📁", "folder"), e("💼", "briefcase"), e("💡", "idea bulb"),
      e("🛠️", "tools"), e("🐛", "bug"), e("🔒", "lock"), e("🔑", "key"), e("☕", "coffee"),
      e("🍕", "pizza"), e("🎂", "birthday cake"), e("🌴", "holiday palm"), e("🏠", "home"),
      e("✈️", "airplane travel"), e("🇮🇳", "flag india"),
    ],
  },
];

/** Apply a skin tone to an emoji that accepts one (the modifier follows its first code point). */
export function withTone(entry: EmojiEntry, modifier: string): string {
  if (!entry.tone || !modifier) return entry.char;
  const [first, ...rest] = Array.from(entry.char);
  return first + modifier + rest.join("");
}

/** User-perceived characters. Falls back to code points where Intl.Segmenter is missing. */
export function graphemes(text: string): string[] {
  const Seg = (Intl as unknown as { Segmenter?: typeof Intl.Segmenter }).Segmenter;
  if (Seg) {
    return Array.from(new Seg(undefined, { granularity: "grapheme" }).segment(text), (s) => s.segment);
  }
  return Array.from(text);
}

/** Initials for an avatar: first character of the first two words, emoji kept whole. */
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const first = (w: string | undefined) => (w ? (graphemes(w)[0] ?? "") : "");
  return (first(parts[0]) + first(parts[1])).toUpperCase() || "?";
}

export function searchEmoji(query: string): EmojiEntry[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  return EMOJI_GROUPS.flatMap((g) => g.items).filter((it) => it.name.includes(q));
}
