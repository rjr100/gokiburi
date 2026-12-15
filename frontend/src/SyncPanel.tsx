import { useEffect, useState } from "react";
import { KnowledgePanel } from "./KnowledgePanel";

type SyncStatus = {
  state: "idle" | "running";
  last_success_at: string | null;
  latest_run: {
    counts: { subjects: number; assignments: number; review_statistics: number } | null;
    error: { message: string } | null;
  } | null;
  user: { username: string; level: number } | null;
};

const localTime = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

async function fetchStatus(url: string, init: RequestInit, fallback: string): Promise<SyncStatus> {
  const response = await fetch(url, init).catch(() => null);
  const body = await response?.json().catch(() => null);
  if (response?.ok && body) return body;
  const message = body?.detail?.message;
  throw new Error(typeof message === "string" ? message : fallback);
}

export function SyncPanel() {
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    let poll: number | undefined;

    async function loadStatus() {
      try {
        const current = await fetchStatus(
          "/api/v1/sync/status",
          { signal: request.signal },
          "Could not check the WaniKani sync status.",
        );
        if (request.signal.aborted) return;
        setStatus(current);
        setLoadError(null);
        if (current.state === "running") poll = window.setTimeout(loadStatus, 1500);
      } catch (error) {
        if (!request.signal.aborted && error instanceof Error) setLoadError(error.message);
      }
    }

    void loadStatus();
    return () => {
      request.abort();
      window.clearTimeout(poll);
    };
  }, [reload]);

  async function synchronize(full: boolean) {
    setSubmitting(true);
    setSyncError(null);
    try {
      const current = await fetchStatus(
        "/api/v1/sync",
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ full }) },
        "Could not sync WaniKani. Try again.",
      );
      setStatus(current);
    } catch (error) {
      if (error instanceof Error) setSyncError(error.message);
      setReload((count) => count + 1);
    } finally {
      setSubmitting(false);
    }
  }

  const isSyncing = submitting || status?.state === "running";
  const error = syncError ?? status?.latest_run?.error?.message;
  const counts = status?.latest_run?.counts;

  return (
    <section className="mt-8 rounded-2xl border border-stone-200 bg-white px-6 py-6 sm:px-10" aria-labelledby="sync-heading">
      <h2 id="sync-heading" className="text-lg font-semibold">WaniKani sync</h2>
      <div role="status" className="mt-2 text-sm text-stone-700">
        {isSyncing && <p>Syncing WaniKani…</p>}
        {!status && !loadError && <p>Checking sync status…</p>}
        {status?.user && <p>{status.user.username} · Level {status.user.level}</p>}
        {status?.last_success_at ? (
          <p>
            Last successful sync{" "}
            <time dateTime={status.last_success_at}>{localTime.format(new Date(status.last_success_at))}</time>
          </p>
        ) : status && <p>First sync pending.</p>}
        {counts && (
          <p>Last sync received {counts.subjects} subjects, {counts.assignments} assignments and {counts.review_statistics} review records.</p>
        )}
      </div>

      {!isSyncing && error && <p className="mt-3 text-sm text-red-800" role="alert">{error}</p>}
      {loadError && <p className="mt-3 text-sm text-red-800" role="alert">{loadError}</p>}

      <div className="mt-5 flex flex-wrap gap-3">
        <button
          type="button"
          className="rounded-lg bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-700 disabled:opacity-50"
          disabled={!status || isSyncing}
          onClick={() => void synchronize(false)}
        >
          Sync WaniKani
        </button>
        {status?.last_success_at && (
          <button
            type="button"
            className="rounded-lg border border-stone-300 px-4 py-2 text-sm font-medium hover:bg-stone-100 disabled:opacity-50"
            disabled={isSyncing}
            onClick={() => void synchronize(true)}
          >
            Full refresh
          </button>
        )}
        {loadError && (
          <button
            type="button"
            className="rounded-lg border border-stone-300 px-4 py-2 text-sm font-medium hover:bg-stone-100"
            onClick={() => setReload((count) => count + 1)}
          >
            Retry status check
          </button>
        )}
      </div>

      {status && <KnowledgePanel lastSuccessAt={status.last_success_at} />}
    </section>
  );
}
