import { useEffect, useState } from "react";
import { SyncPanel } from "./SyncPanel";

type SourceMode = "mock" | "live";
type Health = {
  status: "ok";
  wanikani_mode: SourceMode;
  generation_mode: SourceMode;
};
type Connection =
  | { state: "loading" | "offline" }
  | { state: "online"; health: Health };

const modeLabels: Record<SourceMode, string> = { mock: "Mock", live: "Live" };

function isSourceMode(value: unknown): value is SourceMode {
  return value === "mock" || value === "live";
}

function isHealth(value: unknown): value is Health {
  return (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    value.status === "ok" &&
    "wanikani_mode" in value &&
    isSourceMode(value.wanikani_mode) &&
    "generation_mode" in value &&
    isSourceMode(value.generation_mode)
  );
}

export function App() {
  const [connection, setConnection] = useState<Connection>({ state: "loading" });

  useEffect(() => {
    const request = new AbortController();

    async function checkHealth() {
      try {
        const response = await fetch("/api/v1/health", { signal: request.signal });
        if (!response.ok) throw new Error("Health check failed");

        const health: unknown = await response.json();
        if (!isHealth(health)) throw new Error("Unexpected health response");
        if (!request.signal.aborted) setConnection({ state: "online", health });
      } catch {
        if (!request.signal.aborted) setConnection({ state: "offline" });
      }
    }

    void checkHealth();
    return () => request.abort();
  }, []);

  return (
    <main className="mx-auto w-full max-w-3xl px-6 py-12 sm:px-10 sm:py-20">
      <header className="mb-12 sm:mb-16">
        <h1 className="text-5xl font-semibold tracking-tight sm:text-6xl">gokiburi</h1>
        <p className="mt-3 text-lg text-stone-700">
          Japanese reading practice based on your WaniKani progress.
        </p>
      </header>

      {connection.state === "online" && <SyncPanel />}

      <section className="mt-8 rounded-2xl border border-stone-200 bg-white px-6 py-8 sm:px-10 sm:py-12">
        <h2 className="text-sm font-medium text-stone-600">Sample passage</h2>
        <p lang="ja" className="japanese mt-5 text-3xl leading-relaxed sm:text-4xl">
          今日は、本を読みます。
        </p>
      </section>

      <section
        className="mt-8 border-t border-stone-300 pt-5 text-sm text-stone-700"
        aria-label="Local API"
      >
        <div role="status">
          {connection.state === "loading" && <p>Checking the local API…</p>}
          {connection.state === "offline" && (
            <p>The local API is unavailable. Start the backend and reload this page.</p>
          )}
          {connection.state === "online" && (
            <p className="font-medium text-emerald-800">Local API connected</p>
          )}
        </div>
        {connection.state === "online" && (
          <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
            <div className="flex gap-2">
              <dt>WaniKani mode</dt>
              <dd className="font-semibold">{modeLabels[connection.health.wanikani_mode]}</dd>
            </div>
            <div className="flex gap-2">
              <dt>Generation mode</dt>
              <dd className="font-semibold">{modeLabels[connection.health.generation_mode]}</dd>
            </div>
          </dl>
        )}
      </section>
    </main>
  );
}

