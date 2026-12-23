import { afterEach, describe, expect, it } from "vitest";
import { createShortcutMatcher, SEQUENCE_MS, shouldIgnoreKey } from "@/app/shortcuts";

describe("shortcut matcher", () => {
  it("matches single keys and sequences", () => {
    const match = createShortcutMatcher();
    expect(match("i", 0)).toBe("toggle-inspector");
    expect(match(" ", 0)).toBe("toggle-play");
    expect(match("?", 0)).toBe("help");
    expect(match("g", 0)).toBeNull();
    expect(match("c", 100)).toBe("command-center");
    expect(match("G", 200)).toBeNull(); // Caps Lock
    expect(match("E", 300)).toBe("explorer");
  });

  it("a wrong second key cancels the sequence without firing its own shortcut", () => {
    const match = createShortcutMatcher();
    match("g", 0);
    expect(match("i", 10)).toBeNull();
    expect(match("c", 20)).toBeNull();
    expect(match("i", 30)).toBe("toggle-inspector");
  });

  it("forgets the first key after the timeout", () => {
    const match = createShortcutMatcher();
    match("g", 0);
    expect(match("e", SEQUENCE_MS + 1)).toBeNull();
  });
});

describe("shouldIgnoreKey", () => {
  afterEach(() => document.body.replaceChildren());

  /** Dispatches a key on the first element of `html` and reports whether it would be ignored. */
  const ignored = (html: string, key: string, init: KeyboardEventInit = {}) => {
    document.body.innerHTML = html;
    let result: boolean | undefined;
    const listener = (e: KeyboardEvent) => (result = shouldIgnoreKey(e));
    window.addEventListener("keydown", listener);
    (document.body.firstElementChild ?? document.body).dispatchEvent(
      new KeyboardEvent("keydown", { key, bubbles: true, ...init }),
    );
    window.removeEventListener("keydown", listener);
    return result;
  };

  it("lets the workstation have keys pressed on the page", () => {
    expect(ignored("", " ")).toBe(false);
    expect(ignored('<div tabindex="0" role="row"></div>', " ")).toBe(false);
  });

  it("ignores keys typed into fields", () => {
    expect(ignored("<input>", "i")).toBe(true);
    expect(ignored("<select></select>", "g")).toBe(true);
    expect(ignored('<button role="combobox"></button>', "g")).toBe(true);
  });

  it("leaves Space to buttons and graph nodes, but not letter keys", () => {
    expect(ignored("<button></button>", " ")).toBe(true);
    expect(ignored('<svg><g role="button"></g></svg>', "i")).toBe(false);
    expect(ignored('<div role="button"></div>', " ")).toBe(true);
    expect(ignored("<button></button>", "i")).toBe(false);
  });

  it("ignores browser shortcuts, held keys and anything behind a modal", () => {
    expect(ignored("", "i", { ctrlKey: true })).toBe(true);
    expect(ignored("", " ", { repeat: true })).toBe(true);
    expect(ignored('<div data-slot="dialog-overlay" data-state="open"></div>', "i")).toBe(true);
  });
});
