import { useEffect, useState } from "react";

const subjectTypes = [
  ["kanji", "Kanji"],
  ["vocabulary", "Vocabulary"],
  ["kana_vocabulary", "Kana vocabulary"],
  ["radical", "Radicals"],
] as const;

type SubjectType = (typeof subjectTypes)[number][0];
type Counts = {
  total: number;
  known: number;
  unlearned: number;
  recently_learned: number;
  well_established: number;
  problematic: number;
};
type Breakdown = Record<SubjectType, Counts>;

const number = new Intl.NumberFormat();

export function KnowledgePanel({ lastSuccessAt }: { lastSuccessAt: string | null }) {
  const [breakdown, setBreakdown] = useState<Breakdown | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!lastSuccessAt) return;
    const request = new AbortController();

    async function loadProfile() {
      try {
        const response = await fetch("/api/v1/knowledge/summary", { signal: request.signal });
        if (!response.ok) throw new Error("Knowledge summary request failed");
        const { by_subject_type }: { by_subject_type: Breakdown } = await response.json();
        if (!by_subject_type || subjectTypes.some(([type]) => !by_subject_type[type])) {
          throw new Error("Invalid knowledge summary");
        }
        if (!request.signal.aborted) {
          setBreakdown(by_subject_type);
          setLoadError(false);
        }
      } catch {
        if (!request.signal.aborted) setLoadError(true);
      }
    }

    void loadProfile();
    return () => request.abort();
  }, [lastSuccessAt, attempt]);

  return (
    <section className="mt-6 border-t border-stone-200 pt-5" aria-labelledby="knowledge-heading">
      <h3 id="knowledge-heading" className="mb-3 text-lg font-semibold">Knowledge profile</h3>
      {!lastSuccessAt && <p className="text-sm text-stone-600">Sync WaniKani to see what you’ve learned.</p>}
      {lastSuccessAt && !breakdown && !loadError && (
        <p role="status" className="text-sm text-stone-600">Loading knowledge profile…</p>
      )}
      {lastSuccessAt && breakdown && (
        <ul className="grid gap-3 sm:grid-cols-2">
          {subjectTypes.map(([type, label]) => (
            <KnowledgeCard key={type} label={label} counts={breakdown[type]} />
          ))}
        </ul>
      )}
      {lastSuccessAt && loadError && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <p role="alert" className="text-red-800">
            {breakdown ? "Could not refresh the knowledge profile." : "Could not load the knowledge profile."}
          </p>
          <button
            type="button"
            className="rounded px-1 py-2 font-medium underline underline-offset-2"
            onClick={() => {
              setLoadError(false);
              setAttempt((count) => count + 1);
            }}
          >
            Retry profile
          </button>
        </div>
      )}
    </section>
  );
}

function KnowledgeCard({ label, counts }: { label: string; counts: Counts }) {
  const learnedPercent = counts.total ? (100 * counts.known) / counts.total : 0;

  return (
    <li className="min-w-0 rounded-xl border border-stone-200 bg-stone-50 p-4">
      <h4 className="text-sm font-semibold text-stone-800">{label}</h4>
      <p className="mt-2 text-sm text-stone-600 tabular-nums">
        <strong className="text-xl font-semibold text-stone-900">{number.format(counts.known)}</strong>{" "}
        of {number.format(counts.total)} learned
      </p>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-stone-200" aria-hidden="true">
        <div className="h-full rounded-full bg-emerald-700" style={{ width: `${learnedPercent}%` }} />
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-3 text-xs min-[380px]:grid-cols-3">
        <div>
          <dt className="text-stone-600">Recently learned</dt>
          <dd className="mt-0.5 font-semibold tabular-nums">{number.format(counts.recently_learned)}</dd>
        </div>
        <div>
          <dt className="text-stone-600">Well-established</dt>
          <dd className="mt-0.5 font-semibold tabular-nums">{number.format(counts.well_established)}</dd>
        </div>
        <div>
          <dt className="text-stone-600">Unlearned</dt>
          <dd className="mt-0.5 font-semibold tabular-nums">{number.format(counts.unlearned)}</dd>
        </div>
      </dl>
      {counts.problematic > 0 && (
        <p className="mt-3 text-xs font-medium text-amber-900">{number.format(counts.problematic)} flagged for practice</p>
      )}
    </li>
  );
}
