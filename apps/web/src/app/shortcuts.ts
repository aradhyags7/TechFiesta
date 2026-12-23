/** Keyboard shortcut map. The help dialog renders this list, so the two cannot drift apart. */
export type ShortcutId = "command-center" | "explorer" | "toggle-inspector" | "toggle-play" | "help";

export interface Shortcut {
  id: ShortcutId;
  /** One key, or a sequence pressed one after the other. Values are KeyboardEvent.key, lowercase. */
  keys: string[];
  label: string;
}

export const SHORTCUTS: Shortcut[] = [
  { id: "command-center", keys: ["g", "c"], label: "Go to Command Center" },
  { id: "explorer", keys: ["g", "e"], label: "Go to Network Explorer" },
  { id: "toggle-inspector", keys: ["i"], label: "Show or hide the inspector" },
  { id: "toggle-play", keys: [" "], label: "Play or pause the replay" },
  { id: "help", keys: ["?"], label: "Show keyboard shortcuts" },
];

export const keyLabel = (key: string) => (key === " " ? "Space" : key);

/** How long a first key such as "g" waits for the second. */
export const SEQUENCE_MS = 1200;

/** Matches keys to shortcuts, remembering the first key of a sequence. */
export function createShortcutMatcher() {
  let first: { key: string; at: number } | null = null;
  return (rawKey: string, now: number): ShortcutId | null => {
    const key = rawKey.toLowerCase();
    const pending = first && now - first.at <= SEQUENCE_MS ? first.key : null;
    first = null;
    // A wrong second key cancels the sequence and does nothing else.
    if (pending) return SHORTCUTS.find((s) => s.keys[0] === pending && s.keys[1] === key)?.id ?? null;
    if (SHORTCUTS.some((s) => s.keys.length > 1 && s.keys[0] === key)) {
      first = { key, at: now };
      return null;
    }
    return SHORTCUTS.find((s) => s.keys.length === 1 && s.keys[0] === key)?.id ?? null;
  };
}

const TYPING =
  'input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"], [role="combobox"], [role="listbox"], [role="menu"]';
const USES_SPACE = 'button, summary, [role="button"], [role="radio"], [role="checkbox"], [role="switch"], [role="tab"]';
/** Only modal dialogs and sheets render an overlay, so the inspector drawer does not count. */
const MODAL_OPEN = '[data-slot="dialog-overlay"][data-state="open"], [data-slot="sheet-overlay"][data-state="open"]';

/** True when the key belongs to whatever has focus, not to the workstation. */
export function shouldIgnoreKey(e: KeyboardEvent): boolean {
  if (e.defaultPrevented || e.repeat || e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return true;
  if (document.querySelector(MODAL_OPEN)) return true;
  const target = e.target instanceof Element ? e.target : null;
  if (!target) return false;
  return !!target.closest(TYPING) || (e.key === " " && !!target.closest(USES_SPACE));
}
