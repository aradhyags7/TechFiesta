/**
 * Light or dark theme. index.html sets <html data-theme> before the first paint
 * (the saved choice, else the system setting), and this store starts from it.
 * Until the user picks one, the theme follows the system setting as it changes.
 */
import { create } from "zustand";
import { themes, type ThemeName, type ThemeTokens } from "@/styles/tokens";

/** Must match the key read by the inline script in index.html. */
export const THEME_KEY = "stratum-theme";
const SYSTEM_LIGHT = "(prefers-color-scheme: light)";

function systemTheme(): ThemeName {
  return window.matchMedia?.(SYSTEM_LIGHT).matches ? "light" : "dark";
}

function savedTheme(): ThemeName | null {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null; // storage blocked: the theme still works, it just is not remembered
  }
}

function initialTheme(): ThemeName {
  const set = document.documentElement.dataset.theme;
  return set === "light" || set === "dark" ? set : (savedTheme() ?? systemTheme());
}

function apply(theme: ThemeName) {
  document.documentElement.dataset.theme = theme;
}

interface ThemeState {
  theme: ThemeName;
  setTheme: (theme: ThemeName) => void;
  toggle: () => void;
}

export const useTheme = create<ThemeState>((set, get) => ({
  theme: initialTheme(),
  setTheme: (theme) => {
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      // not remembered, still applied
    }
    apply(theme);
    set({ theme });
  },
  toggle: () => get().setTheme(get().theme === "light" ? "dark" : "light"),
}));

apply(useTheme.getState().theme);

// Follow the system setting until the user makes a choice of their own.
window.matchMedia?.(SYSTEM_LIGHT)?.addEventListener?.("change", () => {
  if (savedTheme()) return;
  const theme = systemTheme();
  apply(theme);
  useTheme.setState({ theme });
});

const tokensOf = ({ theme }: Pick<ThemeState, "theme">) => themes[theme];

/** The current colours, for renderers that cannot use CSS classes. Re-renders when they change. */
export function useTokens(): ThemeTokens {
  return useTheme(tokensOf);
}

/** The current colours outside React, e.g. when a canvas renderer starts. */
export function currentTokens(): ThemeTokens {
  return tokensOf(useTheme.getState());
}
