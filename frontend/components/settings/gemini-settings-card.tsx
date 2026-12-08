"use client";

import { useEffect, useState } from "react";
import { deleteGeminiKey, getGeminiStatus, saveGeminiKey } from "@/lib/api";
import type { GeminiStatus } from "@/types/import";

export function GeminiSettingsCard() {
  const [status, setStatus] = useState<GeminiStatus | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const next = await getGeminiStatus();
    setStatus(next);
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const next = await getGeminiStatus();
        if (!cancelled) {
          setStatus(next);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load Gemini status");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function onSave() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const next = await saveGeminiKey(apiKey);
      setStatus(next);
      setApiKey("");
      setMessage("Gemini API key saved to the OS keyring.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save Gemini key");
    } finally {
      setBusy(false);
    }
  }

  async function onDelete() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const next = await deleteGeminiKey();
      setStatus(next);
      setMessage("Gemini API key removed from the OS keyring.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete Gemini key");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-8 max-w-xl space-y-4 rounded-lg border border-zinc-200 bg-white px-5 py-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Gemini API</h2>
        <p className="mt-1 text-sm text-zinc-600">
          Keys are stored in the OS keyring (`{status?.keyring_service ?? "job-assistant"}`), never in `.env`
          or source files.
        </p>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}

      <dl className="grid gap-2 text-sm">
        <div className="flex justify-between gap-4">
          <dt className="text-zinc-500">Configured</dt>
          <dd className="font-medium">{status?.configured ? "Yes" : "No"}</dd>
        </div>
        <div className="flex justify-between gap-4">
          <dt className="text-zinc-500">Masked key</dt>
          <dd className="font-mono text-xs">{status?.masked_key ?? "—"}</dd>
        </div>
        <div className="flex justify-between gap-4">
          <dt className="text-zinc-500">Model ID</dt>
          <dd className="font-mono text-xs">{status?.model_id ?? "—"}</dd>
        </div>
      </dl>

      <label className="flex flex-col gap-2 text-sm">
        <span className="font-medium text-zinc-800">API key</span>
        <input
          type="password"
          value={apiKey}
          onChange={(event) => setApiKey(event.target.value)}
          placeholder="Paste Gemini API key"
          className="rounded-md border border-zinc-300 px-3 py-2"
          autoComplete="off"
        />
      </label>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => void onSave()}
          disabled={busy || apiKey.trim().length < 8}
          className="rounded-md bg-zinc-900 px-3 py-1.5 text-sm text-white disabled:opacity-50"
        >
          Save to keyring
        </button>
        <button
          type="button"
          onClick={() => void onDelete()}
          disabled={busy || !status?.configured}
          className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm disabled:opacity-50"
        >
          Remove key
        </button>
        <button
          type="button"
          onClick={() => void refresh().catch((err) => setError(String(err)))}
          disabled={busy}
          className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm disabled:opacity-50"
        >
          Refresh status
        </button>
      </div>
    </section>
  );
}
