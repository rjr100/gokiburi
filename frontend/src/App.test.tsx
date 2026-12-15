import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("shows the configured source modes after a successful health check", async () => {
  const fetchHealth = vi.fn().mockImplementation((url: string) => Promise.resolve(
    url === "/api/v1/health"
      ? Response.json({ status: "ok", wanikani_mode: "mock", generation_mode: "live" })
      : Response.json({ state: "idle", last_success_at: null, latest_run: null, user: null }),
  ));
  vi.stubGlobal("fetch", fetchHealth);

  render(<App />);

  expect(screen.getByRole("status")).toHaveTextContent("Checking the local API");
  expect(await screen.findByText("Local API connected")).toBeInTheDocument();
  expect(screen.getByText("WaniKani mode").nextElementSibling).toHaveTextContent("Mock");
  expect(screen.getByText("Generation mode").nextElementSibling).toHaveTextContent("Live");
  expect(fetchHealth).toHaveBeenCalledWith("/api/v1/health", { signal: expect.any(AbortSignal) });
});

test.each([
  ["HTTP error", new Response(null, { status: 503 })],
  ["unexpected JSON", Response.json({ status: "ok", wanikani_mode: "other" })],
])("shows the offline message after a health check returns %s", async (_failure, response) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

  render(<App />);

  expect(await screen.findByText(/The local API is unavailable/)).toBeInTheDocument();
  expect(screen.queryByText("Generation mode")).not.toBeInTheDocument();
});
