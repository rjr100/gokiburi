import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { SyncPanel } from "./SyncPanel";

const empty = { state: "idle", last_success_at: null, latest_run: null, user: null };
const synced = {
  state: "idle",
  last_success_at: "2026-01-02T03:04:05Z",
  latest_run: { counts: { subjects: 5, assignments: 4, review_statistics: 3 }, error: null },
  user: { username: "mock-reader", level: 2 },
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("runs a manual sync and enables a full refresh after the first success", async () => {
  const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve(
    Response.json(url.endsWith("/status") ? empty : synced),
  ));
  vi.stubGlobal("fetch", fetchMock);
  render(<SyncPanel />);

  await screen.findByText("First sync pending.");
  const syncButton = screen.getByRole("button", { name: "Sync WaniKani" });
  fireEvent.click(syncButton);
  expect(syncButton).toBeDisabled();
  expect(await screen.findByText("mock-reader · Level 2")).toBeInTheDocument();
  expect(screen.getByText("Last successful sync")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/sync", expect.objectContaining({
    method: "POST",
    body: JSON.stringify({ full: false }),
  }));

  fireEvent.click(screen.getByRole("button", { name: "Full refresh" }));
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/sync", expect.objectContaining({
    method: "POST",
    body: JSON.stringify({ full: true }),
  }));
  await screen.findByText("Last sync received 5 subjects, 4 assignments and 3 review records.");
});

test("keeps the previous sync time and user visible when refresh fails", async () => {
  const message = "WaniKani is temporarily unavailable. Try again shortly.";
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve(
    url.endsWith("/status")
      ? Response.json(synced)
      : Response.json({ detail: { message } }, { status: 503 }),
  )));
  render(<SyncPanel />);

  const lastSync = await screen.findByText("Last successful sync");
  fireEvent.click(screen.getByRole("button", { name: "Sync WaniKani" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(lastSync.querySelector("time")).toHaveAttribute("datetime", synced.last_success_at);
  expect(screen.getByText("mock-reader · Level 2")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sync WaniKani" })).toBeEnabled();
});
