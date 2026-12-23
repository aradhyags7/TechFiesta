/** The guided demo: which step is showing, or null when the tour is off. */
import { create } from "zustand";

interface TourState {
  index: number | null;
  start: () => void;
  stop: () => void;
  go: (index: number) => void;
}

export const useTour = create<TourState>((set) => ({
  index: null,
  start: () => set({ index: 0 }),
  stop: () => set({ index: null }),
  go: (index) => set({ index }),
}));
