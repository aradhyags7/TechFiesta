import { useCallback, useSyncExternalStore } from "react";

/** Below this width the nav and inspector become drawers (Tailwind `xl` = 1280px). */
export const NARROW = "(width < 1280px)";

export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const mql = window.matchMedia?.(query);
      mql?.addEventListener("change", onChange);
      return () => mql?.removeEventListener("change", onChange);
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => window.matchMedia?.(query).matches ?? false);
}
