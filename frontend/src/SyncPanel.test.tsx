import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { SyncPanel } from "./SyncPanel";

const empty = { state: "idle", last_success_at: null, latest_run: null, user: null };
const synced = {
  state: "idle",
  last_success_at: "2026-01-02T03:04:05Z",
  latest_run: { counts: { subjects: 5, assignments: 4, review_statistics: 3 }, error: null },
  user: { username: "mock-reader", level: 2 },
};
const refreshed = { ...synced, last_success_at: "2026-01-03T03:04:05Z" };
const counts = {
  total: 10, known: 1, recently_learned: 1, well_established: 0, unlearned: 9, problematic: 0,
};

function profileResponse(updated = false) {
  return Response.json({
    by_subject_type: {
      radical: counts,
      kanji: counts,
      vocabulary: updated ? { ...counts, known: 2, well_established: 1, unlearned: 8, problematic: 2 } : counts,
      kana_vocabulary: counts,
    },
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("loads the knowledge profile after a first sync and updates it after a full refresh", async () => {
  let latest: typeof empty | typeof synced = empty;
  const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/status")) return Response.json(latest);
    if (url.endsWith("/summary")) return profileResponse(latest === refreshed);
    latest = init?.body === JSON.stringify({ full: true }) ? refreshed : synced;
    return Response.json(latest);
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<SyncPanel />);

  await screen.findByText("First sync pending.");
  expect(screen.getByText("Sync WaniKani to see what you’ve learned.")).toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalledWith("/api/v1/knowledge/summary", expect.anything());
  const syncButton = screen.getByRole("button", { name: "Sync WaniKani" });
  fireEvent.click(syncButton);
  expect(syncButton).toBeDisabled();
  expect(await screen.findByText("mock-reader · Level 2")).toBeInTheDocument();
  expect(screen.getByText("Last successful sync")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/sync", expect.objectContaining({
    method: "POST",
    body: JSON.stringify({ full: false }),
  }));
  expect(await screen.findByRole("heading", { name: "Kana vocabulary" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Full refresh" }));
  expect(fetchMock).toHaveBeenCalledWith("/api/v1/sync", expect.objectContaining({
    method: "POST",
    body: JSON.stringify({ full: true }),
  }));
  expect(await screen.findByText("2 flagged for practice")).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/summary"))).toHaveLength(2);
});

test("shows the previously synced profile and keeps it visible when refresh fails", async () => {
  const message = "WaniKani is temporarily unavailable. Try again shortly.";
  const fetchMock = vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith("/status")) return Response.json(synced);
    if (url.endsWith("/summary")) return profileResponse();
    return Response.json({ detail: { message } }, { status: 503 });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<SyncPanel />);

  const lastSync = await screen.findByText("Last successful sync");
  const profile = screen.getByRole("region", { name: "Knowledge profile" });
  await within(profile).findByRole("heading", { name: "Kanji" });
  expect(fetchMock).not.toHaveBeenCalledWith("/api/v1/sync", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "Sync WaniKani" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(lastSync.querySelector("time")).toHaveAttribute("datetime", synced.last_success_at);
  expect(screen.getByText("mock-reader · Level 2")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sync WaniKani" })).toBeEnabled();
  expect(within(profile).getByRole("heading", { name: "Kanji" })).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([url]) => url.endsWith("/summary"))).toHaveLength(1);
});
