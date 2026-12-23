import { useEffect, useRef } from "react";
import { createShortcutMatcher, shouldIgnoreKey, type ShortcutId } from "@/app/shortcuts";

/** Registers the workstation shortcuts. Call once, from the shell. */
export function useShortcuts(onShortcut: (id: ShortcutId) => void) {
  const handler = useRef(onShortcut);
  useEffect(() => {
    handler.current = onShortcut;
  });
  useEffect(() => {
    const match = createShortcutMatcher();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Shift" || shouldIgnoreKey(e)) return;
      const id = match(e.key, performance.now());
      if (!id) return;
      e.preventDefault(); // e.g. Space would also scroll the page
      handler.current(id);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
