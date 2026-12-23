/** The detector for a replay that plays but delivers nothing. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Providers } from "@/app/providers";
import { PlaybackBar } from "@/components/controls/PlaybackBar";
import { transactions } from "@/mocks/fixtures/syntheticDemo";
import { usePlayback } from "@/stores/playback";
import * as fixtureReplay from "@/visualization/simulation/fixtureReplay";
import { STALL_MS, watchReplay } from "@/visualization/simulation/replayWatch";

const store = () => usePlayback.getState();
let warn: ReturnType<typeof vi.spyOn>;
let stop: () => void = () => {};

beforeEach(() => {
  store().reset();
  warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  vi.spyOn(console, "debug").mockImplementation(() => {});
});
afterEach(() => {
  stop();
  stop = () => {};
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("watchReplay", () => {
  const watch = (remaining: number | null) => {
    vi.useFakeTimers();
    stop = watchReplay(() => remaining);
  };

  it("warns once, with the playback state, when nothing arrives", () => {
    watch(12);
    store().seek("2026-01-01T10:15:00Z");
    store().play();
    vi.advanceTimersByTime(STALL_MS - 1);
    expect(warn).not.toHaveBeenCalled();
    vi.advanceTimersByTime(STALL_MS * 3);
    expect(warn).toHaveBeenCalledTimes(1);
    const message = String(warn.mock.calls[0]![0]);
    expect(message).toContain('"status":"playing"');
    expect(message).toContain('"asOf":"2026-01-01T10:15:00Z"');
    expect(message).toContain('"remaining":12');
  });

  it("warns at once when a replay ends without delivering what was left", () => {
    watch(12);
    store().play();
    store().setStatus("ended");
    expect(warn).toHaveBeenCalledTimes(1);
  });

  it("says so when the transactions never loaded", () => {
    watch(null);
    store().play();
    vi.advanceTimersByTime(STALL_MS);
    expect(String(warn.mock.calls[0]![0])).toContain("transactions not loaded");
  });

  it("stays quiet for a working, paused, reset or finished replay", () => {
    watch(12);
    store().play();
    store().apply(store().generation, fixtureReplay.toEnvelope(transactions[0]!));
    vi.advanceTimersByTime(STALL_MS * 2);
    store().pause();
    store().play();
    store().pause();
    vi.advanceTimersByTime(STALL_MS * 2);
    store().play();
    store().reset();
    vi.advanceTimersByTime(STALL_MS * 2);
    stop();
    stop = watchReplay(() => 0);
    store().play();
    store().setStatus("ended");
    expect(warn).not.toHaveBeenCalled();
  });

  it("checks again after a resume, even if events arrived earlier", () => {
    watch(12);
    store().play();
    store().apply(store().generation, fixtureReplay.toEnvelope(transactions[0]!));
    store().pause();
    store().play();
    vi.advanceTimersByTime(STALL_MS);
    expect(warn).toHaveBeenCalledTimes(1);
  });
});

describe("playback bar", () => {
  const openAndSeek = async () => {
    render(<Providers><PlaybackBar /></Providers>);
    fireEvent.click(await screen.findByRole("button", { name: /^S1 / }));
    fireEvent.click(screen.getByRole("button", { name: "Run live demo" }));
  };

  it("notices a driver that never delivers", async () => {
    vi.spyOn(fixtureReplay, "createFixtureReplay").mockReturnValue({ start: () => {}, stop: () => {} });
    await openAndSeek();
    await waitFor(() => expect(warn).toHaveBeenCalled(), { timeout: STALL_MS + 1000 });
    const after = transactions.filter((t) => t.timestamp > "2026-01-01T10:15:00Z").length;
    expect(String(warn.mock.calls[0]![0])).toContain(`"remaining":${after}`);
  });

  it("delivers events on every play after a seek", async () => {
    await openAndSeek();
    for (let i = 0; i < 10; i++) {
      await waitFor(() => expect(store().events.length).toBeGreaterThan(0));
      fireEvent.click(screen.getByRole("button", { name: "Pause" }));
      fireEvent.click(screen.getByRole("button", { name: /^S1 / }));
      expect(store().events).toHaveLength(0);
      await waitFor(() => expect(store().status).toBe("paused"));
      fireEvent.click(screen.getByRole("button", { name: "Run live demo" }));
    }
    expect(warn).not.toHaveBeenCalled();
  });

  it("resumes by itself after a seek made while playing", async () => {
    await openAndSeek();
    for (let i = 0; i < 5; i++) {
      await waitFor(() => expect(store().events.length).toBeGreaterThan(0));
      const generation = store().generation;
      fireEvent.click(screen.getByRole("button", { name: /^S1 / }));
      expect(store()).toMatchObject({ generation: generation + 1, events: [], status: "buffering" });
      await waitFor(() => expect(store().status).toBe("playing"));
    }
    await waitFor(() => expect(store().events.length).toBeGreaterThan(0));
    expect(warn).not.toHaveBeenCalled();
  });
});
