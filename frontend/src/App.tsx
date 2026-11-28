import { useEffect, useState } from "react";

type Health = { status: string; openai_key_configured: boolean };

// M0 placeholder. Storefront pages, modes and overlays arrive in M2.
export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setHealth)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900">
      {/* Persistent disclaimer banner (CLAUDE.md §9) */}
      <div className="bg-amber-100 px-4 py-2 text-center text-sm text-amber-900">
        Academic prototype — not affiliated with Under Armour. Store stock is simulated.
      </div>
      <main className="mx-auto max-w-3xl p-8">
        <h1 className="text-2xl font-semibold">Turnaround storefront prototype</h1>
        <p className="mt-2 text-neutral-600">Scaffold (M0). Catalog and both modes arrive in M2.</p>
        <p className="mt-6 text-sm">
          Backend:{" "}
          {health ? (
            <span className="font-medium text-green-700">{health.status}</span>
          ) : error ? (
            <span className="font-medium text-red-700">unreachable ({error})</span>
          ) : (
            "checking…"
          )}
        </p>
      </main>
    </div>
  );
}
