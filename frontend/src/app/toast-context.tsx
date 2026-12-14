import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { FORBIDDEN_MESSAGE, setOnForbidden } from "./forbidden-events";

interface Toast {
  id: number;
  message: string;
  kind: "success" | "error" | "warning" | "info";
}

interface ToastContextValue {
  notify: (message: string, kind?: Toast["kind"]) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

let nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const showing = useRef(new Set<string>());

  const notify = useCallback((message: string, kind: Toast["kind"] = "success") => {
    // The same message already on screen is not stacked again (a 403 is announced by
    // the api client and often by the screen's own error toast too).
    const sig = `${kind}:${message}`;
    if (showing.current.has(sig)) return;
    showing.current.add(sig);
    const id = nextId++;
    setToasts((t) => [...t, { id, message, kind }]);
    setTimeout(() => {
      showing.current.delete(sig);
      setToasts((t) => t.filter((toast) => toast.id !== id));
    }, 4000);
  }, []);

  // C4: every 403 tells the person, even on a screen that swallows its errors.
  useEffect(() => {
    setOnForbidden(() => notify(FORBIDDEN_MESSAGE, "error"));
    return () => setOnForbidden(null);
  }, [notify]);

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div className="toast-stack">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            {t.kind === "warning" && <span style={{ marginRight: "6px" }}>⚠️</span>}
            {t.kind === "info" && <span style={{ marginRight: "6px" }}>ℹ️</span>}
            {t.kind === "success" && <span style={{ marginRight: "6px" }}>✓</span>}
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within ToastProvider");
  return ctx;
}
