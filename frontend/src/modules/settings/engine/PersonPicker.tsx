import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { listEmployees, type Employee } from "../../hr/api";

export interface PickedPerson {
  id: string;
  name: string;
  code: string;
}

export interface PersonPickerProps {
  label: string;
  value: PickedPerson | null;
  onChange: (person: PickedPerson | null) => void;
  placeholder?: string;
  autoFocus?: boolean;
}

const fullName = (e: Employee) => `${e.first_name} ${e.last_name ?? ""}`.trim();

/**
 * Type a name or code, pick a person. A combobox: arrow keys move, Enter picks,
 * Escape closes the list (and only the list). The search runs on the server.
 */
export function PersonPicker({ label, value, onChange, placeholder = "Search by name or code", autoFocus }: PersonPickerProps) {
  const listId = useId();
  const [text, setText] = useState("");
  const [results, setResults] = useState<Employee[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const term = text.trim();
    if (term.length < 2) {
      setResults([]);
      setLoading(false);
      return;
    }
    const mine = ++seq.current;
    setLoading(true);
    const timer = window.setTimeout(() => {
      listEmployees({ q: term, is_active: true, limit: 8 })
        .then((page) => {
          if (mine !== seq.current) return;
          setResults(page.items);
          setFailed(false);
          setActive(0);
        })
        .catch(() => {
          if (mine === seq.current) setFailed(true);
        })
        .finally(() => {
          if (mine === seq.current) setLoading(false);
        });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [text]);

  function pick(e: Employee) {
    onChange({ id: e.id, name: fullName(e), code: e.employee_code });
    setText("");
    setOpen(false);
  }

  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((i) => Math.min(i + 1, Math.max(results.length - 1, 0)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter" && open && results[active]) {
      e.preventDefault();
      pick(results[active]);
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    }
  }

  if (value) {
    return (
      <div className="flex items-center gap-2 rounded-control border border-border bg-surface-subtle px-3 py-2">
        <span className="text-body text-text-primary">
          {value.name} <span className="text-caption text-text-muted">({value.code})</span>
        </span>
        <button
          type="button"
          className="ml-auto text-caption text-accent hover:underline bg-transparent border-0 cursor-pointer"
          onClick={() => onChange(null)}
          aria-label={`Clear ${label.toLowerCase()}`}
        >
          Change
        </button>
      </div>
    );
  }

  const showList = open && text.trim().length >= 2;
  return (
    <div className="relative">
      <input
        role="combobox"
        aria-label={label}
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && results[active] ? `${listId}-${results[active].id}` : undefined}
        autoFocus={autoFocus}
        className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body text-text-primary focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent"
        placeholder={placeholder}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKey}
      />
      {showList && (
        <ul
          id={listId}
          role="listbox"
          aria-label={`${label} results`}
          className="absolute z-20 mt-1 w-full max-h-64 overflow-y-auto rounded-control border border-border bg-surface shadow-card list-none p-1 m-0"
        >
          {loading && <li className="px-3 py-2 text-caption text-text-muted">Searching…</li>}
          {!loading && failed && (
            <li className="px-3 py-2 text-caption text-danger">Search failed. Try again.</li>
          )}
          {!loading && !failed && results.length === 0 && (
            <li className="px-3 py-2 text-caption text-text-muted">No one matches “{text.trim()}”.</li>
          )}
          {!loading &&
            results.map((e, i) => (
              <li
                key={e.id}
                id={`${listId}-${e.id}`}
                role="option"
                aria-selected={i === active}
                className={`px-3 py-2 rounded-control cursor-pointer text-body ${
                  i === active ? "bg-accent-bg text-text-primary" : "text-text-secondary"
                }`}
                onMouseDown={(ev) => {
                  ev.preventDefault();
                  pick(e);
                }}
                onMouseEnter={() => setActive(i)}
              >
                {fullName(e)} <span className="text-caption text-text-muted">· {e.employee_code}</span>
              </li>
            ))}
        </ul>
      )}
    </div>
  );
}
