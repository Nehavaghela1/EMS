import type { CSSProperties } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getChatSettings, updateChatSettings, type ChatThemeId } from "./api";

/**
 * 9A G5: the supplied chat themes. Backgrounds and the accent colour only, made from
 * plain colours, gradients and generated patterns: no pictures, no artwork.
 */
export interface ChatTheme {
  id: ChatThemeId;
  label: string;
  background: string;
  accent: string | null;
}

export const CHAT_THEMES: ChatTheme[] = [
  { id: "plain", label: "Plain", background: "var(--color-surface)", accent: null },
  { id: "mist", label: "Mist", background: "linear-gradient(180deg, #f5f7fb 0%, #e9eef7 100%)", accent: "#3b6fd8" },
  { id: "dusk", label: "Dusk", background: "linear-gradient(160deg, #f4effa 0%, #fbeef1 100%)", accent: "#7a4fc9" },
  { id: "mint", label: "Mint", background: "#eef8f3", accent: "#1f8a5b" },
  {
    id: "dots",
    label: "Dots",
    background: "radial-gradient(circle, #d7dce5 1px, transparent 1.2px) 0 0 / 16px 16px, var(--color-surface)",
    accent: null,
  },
  {
    id: "grid",
    label: "Grid",
    background:
      "linear-gradient(#e6e9ef 1px, transparent 1px) 0 0 / 20px 20px, linear-gradient(90deg, #e6e9ef 1px, transparent 1px) 0 0 / 20px 20px, var(--color-surface)",
    accent: "#0f766e",
  },
];

export function themeById(id: string | undefined): ChatTheme {
  return CHAT_THEMES.find((t) => t.id === id) ?? CHAT_THEMES[0];
}

/** Inline style for a chat surface: its background, and the accent re-pointed inside it. */
export function chatThemeStyle(theme: ChatTheme): CSSProperties {
  const style: Record<string, string> = { background: theme.background };
  if (theme.accent) {
    style["--color-accent"] = theme.accent;
    style["--color-accent-hover"] = theme.accent;
  }
  return style as CSSProperties;
}

/** The signed-in person's theme (stored on the server per person), a setter, and the
 * themes the company offers (package 23: only those are shown to pick from). */
export function useChatTheme(): [ChatTheme, (id: ChatThemeId) => void, string | null, ChatTheme[]] {
  const qc = useQueryClient();
  const settings = useQuery({ queryKey: ["chat", "settings"], queryFn: getChatSettings, staleTime: 60_000 });
  const save = useMutation({
    mutationFn: updateChatSettings,
    onSuccess: (data) => qc.setQueryData(["chat", "settings"], data),
  });
  const error = save.isError ? "Could not save the chat theme." : null;
  const offered = settings.data?.available_themes;
  const choices = offered ? CHAT_THEMES.filter((t) => offered.includes(t.id)) : CHAT_THEMES;
  return [themeById(settings.data?.theme), (id) => save.mutate(id), error, choices];
}
