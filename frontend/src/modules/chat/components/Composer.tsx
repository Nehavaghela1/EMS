import { useRef, useState, type KeyboardEvent } from "react";
import { MentionPicker, mentionMatches } from "./MentionPicker";
import type { ChatPerson } from "../api";

const EMOJI = ["😀", "😂", "😊", "😍", "👍", "👏", "🙏", "🎉", "🔥", "✅", "❤️", "🤔", "😅", "👀", "🚀", "☕"];
const TYPING_EVERY_MS = 3000;

export interface Outgoing {
  body: string;
  mention_employee_ids: string[];
  files: File[];
}

/**
 * Message composer: text, "@" mentions of people in the conversation, emoji and file
 * attachments. Enter sends; Shift+Enter starts a new line.
 */
export function Composer({
  members,
  sending,
  onSend,
  onTyping,
}: {
  members: ChatPerson[];
  sending: boolean;
  onSend: (message: Outgoing) => Promise<unknown> | void;
  onTyping?: () => void;
}) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [mentioned, setMentioned] = useState<ChatPerson[]>([]);
  const [query, setQuery] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const lastTyping = useRef(0);

  const matches = query === null ? [] : mentionMatches(query, members);

  function change(value: string) {
    setText(value);
    const caret = area.current?.selectionStart ?? value.length;
    const m = /(?:^|\s)@([^\s@]*)$/.exec(value.slice(0, caret));
    setQuery(m ? m[1] : null);
    setActive(0);
    if (onTyping && value && Date.now() - lastTyping.current > TYPING_EVERY_MS) {
      lastTyping.current = Date.now();
      onTyping();
    }
  }

  function pick(person: ChatPerson) {
    const caret = area.current?.selectionStart ?? text.length;
    const before = text.slice(0, caret).replace(/@([^\s@]*)$/, `@${person.name} `);
    setText(before + text.slice(caret));
    setMentioned((list) =>
      list.some((p) => p.employee_id === person.employee_id) ? list : [...list, person],
    );
    setQuery(null);
    area.current?.focus();
  }

  async function send() {
    const body = text.trim();
    if (!body || sending) return;
    // A mention removed from the text is not sent.
    const ids = mentioned.filter((p) => body.includes(`@${p.name}`)).map((p) => p.employee_id);
    try {
      await onSend({ body, mention_employee_ids: ids, files });
    } catch {
      return; // the page shows the error; the draft stays
    }
    setText("");
    setFiles([]);
    setMentioned([]);
    setQuery(null);
  }

  function keyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (matches.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActive((i) => (i + 1) % matches.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setActive((i) => (i - 1 + matches.length) % matches.length);
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        pick(matches[active]);
        return;
      }
      if (e.key === "Escape") {
        setQuery(null);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send();
    }
  }

  return (
    <div className="border-t border-border bg-surface p-3">
      {files.length > 0 && (
        <ul aria-label="Files to send" className="flex flex-wrap gap-2 mb-2">
          {files.map((f, i) => (
            <li
              key={`${f.name}-${i}`}
              className="inline-flex items-center gap-2 rounded-control bg-surface-subtle border border-border px-2 py-1 text-caption"
            >
              📎 {f.name}
              <button
                type="button"
                aria-label={`Remove ${f.name}`}
                onClick={() => setFiles((list) => list.filter((_, j) => j !== i))}
                className="text-text-muted hover:text-danger"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="relative flex items-end gap-2">
        {query !== null && (
          <MentionPicker query={query} candidates={members} active={active} onPick={pick} />
        )}
        <button
          type="button"
          aria-label="Attach a file"
          onClick={() => fileInput.current?.click()}
          className="h-9 w-9 shrink-0 rounded-control border border-border text-text-secondary hover:bg-surface-subtle"
        >
          📎
        </button>
        <input
          ref={fileInput}
          type="file"
          multiple
          hidden
          data-testid="chat-file-input"
          accept=".pdf,.jpg,.jpeg,.png,.docx"
          onChange={(e) => {
            const picked = Array.from(e.target.files ?? []);
            setFiles((list) => [...list, ...picked]);
            e.target.value = "";
          }}
        />
        <div className="relative">
          <button
            type="button"
            aria-label="Insert emoji"
            aria-expanded={emojiOpen}
            onClick={() => setEmojiOpen((o) => !o)}
            className="h-9 w-9 shrink-0 rounded-control border border-border hover:bg-surface-subtle"
          >
            😊
          </button>
          {emojiOpen && (
            <div
              role="menu"
              aria-label="Emoji"
              className="absolute bottom-full left-0 mb-2 grid grid-cols-8 gap-1 rounded-card border border-border bg-surface p-2 shadow-card z-10"
            >
              {EMOJI.map((em) => (
                <button
                  key={em}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setText((t) => t + em);
                    setEmojiOpen(false);
                    area.current?.focus();
                  }}
                  className="h-8 w-8 rounded-control hover:bg-surface-subtle"
                >
                  {em}
                </button>
              ))}
            </div>
          )}
        </div>
        <textarea
          ref={area}
          aria-label="Message"
          rows={1}
          value={text}
          maxLength={4000}
          placeholder="Write a message… (@ to mention)"
          onChange={(e) => change(e.target.value)}
          onKeyDown={keyDown}
          className="flex-1 resize-none rounded-control border border-border bg-surface px-3 py-2 text-body text-text-primary focus:outline-none focus:ring-2 focus:ring-accent-bg focus:border-accent"
        />
        <button
          type="button"
          onClick={() => void send()}
          disabled={!text.trim() || sending}
          className="h-9 shrink-0 rounded-control bg-accent px-4 text-body font-medium text-white hover:bg-accent-hover disabled:opacity-50"
        >
          Send
        </button>
      </div>
    </div>
  );
}
