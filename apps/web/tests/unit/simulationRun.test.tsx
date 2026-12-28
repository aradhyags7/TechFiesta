/** Lab on the live API: a simulation request shows the run the API started, never a result made from what was typed. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import type { CreateRunResponse, RunStatusResponse } from "@/api/httpSource";
import { ApiProblem } from "@/api/http";
import { mockSource } from "@/api/mockSource";
import type { DataSource } from "@/api/source";
import { Providers } from "@/app/providers";
import { NO_RESULT, NOT_CONFIRMED } from "@/features/laboratory/SimulationRun";
import { FIXTURE_DEMO, LaboratoryView, NO_LIVE_RESULT } from "@/features/laboratory/View";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import * as B from "./live/backendShapes";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

function open(over: Partial<DataSource>) {
  setSource({ ...mockSource, mode: "live", ...over });
  const router = createMemoryRouter([{ path: "/lab", element: <LaboratoryView /> }], { initialEntries: ["/lab"] });
  render(<Providers><RouterProvider router={router} /></Providers>);
}

function request() {
  const form = screen.getByRole("form", { name: "Simulation configuration" });
  fireEvent.change(within(form).getByLabelText("scenario_id"), { target: { value: "SCN-typed" } });
  fireEvent.change(within(form).getByLabelText(/^seed/), { target: { value: "7" } });
  fireEvent.change(within(form).getByLabelText(/^event_count/), { target: { value: "999" } });
  fireEvent.click(within(form).getByRole("button", { name: "Request simulation" }));
}

const started = B.runStarted("run-1") as CreateRunResponse;
const status = (s: "queued" | "running" | "completed" | "failed") => B.runStatus("run-1", s) as RunStatusResponse;

beforeEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("Lab simulation on the live API", () => {
  it("shows the run and its status as the API gave them, and no result even once completed", async () => {
    const submitSimulation = vi.fn(mockSource.submitSimulation);
    const startSimulationRun = vi.fn(() => Promise.resolve(started));
    open({ submitSimulation, startSimulationRun, getSimulationRun: () => Promise.resolve(status("completed")) });
    expect(screen.queryByText(FIXTURE_DEMO)).toBeNull();
    expect(screen.getByText(NO_LIVE_RESULT)).toBeTruthy();

    request();
    const steps = await screen.findByRole("list", { name: "Request steps" });
    expect(await within(steps).findByText("run-1")).toBeTruthy();
    expect(within(steps).getByText("SYN-D1")).toBeTruthy();
    expect(within(steps).getByText(NOT_CONFIRMED)).toBeTruthy();
    expect(await within(steps).findByText("completed")).toBeTruthy();
    expect(steps.textContent).toContain(NO_RESULT);
    // What was typed appears once, as what was sent.
    expect(steps.textContent!.match(/SCN-typed/g)).toHaveLength(1);
    expect(steps.textContent!.match(/999/g)).toHaveLength(1);
    expect(screen.queryByText(/Synthetic result/)).toBeNull();

    expect(startSimulationRun).toHaveBeenCalledWith({ schema_version: "1.0.0", scenario_id: "SCN-typed", seed: 7, event_count: 999 });
    expect(submitSimulation).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Capture detection output" })).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Play replay" })).toHaveProperty("disabled", true);
  });

  it("asks again while the run is queued or running", async () => {
    const answers = [status("running"), status("failed")];
    const getSimulationRun = vi.fn(() => Promise.resolve(answers.shift() ?? status("failed")));
    open({ startSimulationRun: () => Promise.resolve(started), getSimulationRun });
    request();
    expect(await screen.findByText("running")).toBeTruthy();
    expect(await screen.findByText("failed", undefined, { timeout: 5_000 })).toBeTruthy();
    expect(screen.getByText("The API sent no reason for the failure.")).toBeTruthy();
    expect(getSimulationRun).toHaveBeenCalledTimes(2);
  }, 10_000);

  it("shows the API's error, and no run, when the request is refused", async () => {
    const getSimulationRun = vi.fn(() => Promise.resolve(undefined));
    open({ startSimulationRun: () => Promise.reject(new ApiProblem(400, "invalid_request", "Field 'seed' must be an integer when provided", "SYN-REQ-1", null)), getSimulationRun });
    request();
    expect(await screen.findByText(/The API did not start a run: .*Field 'seed' must be an integer/)).toBeTruthy();
    expect(screen.queryByText("3. Run status")).toBeNull();
    expect(getSimulationRun).not.toHaveBeenCalled();
  });
});
