"use client";

import { useEffect, useState, useTransition } from "react";
import Link from "next/link";
import { AddJobModal } from "@/components/imports/add-job-modal";
import { getDashboardStats, type DashboardStats } from "@/lib/api";

export function DashboardOverview() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [pending, startTransition] = useTransition();

  useEffect(() => {
    startTransition(() => {
      getDashboardStats()
        .then(setStats)
        .catch((err: Error) => setError(err.message));
    });
  }, []);

  const refresh = () => {
    startTransition(() => {
      getDashboardStats()
        .then((next) => {
          setStats(next);
          setError(null);
        })
        .catch((err: Error) => setError(err.message));
    });
  };

  return (
    <section className="mt-8 space-y-6">
      {error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>
      ) : null}
      {message ? (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Active profiles" value={stats?.active_profiles} loading={pending && !stats} />
        <MetricCard label="Canonical jobs" value={stats?.canonical_jobs} loading={pending && !stats} />
        <MetricCard label="Evaluations" value={stats?.evaluations} loading={pending && !stats} />
        <MetricCard
          label="Pending / unreviewed imports"
          value={
            stats
              ? `${stats.pending_imports} / ${stats.unreviewed_imports}`
              : undefined
          }
          loading={pending && !stats}
        />
      </div>

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={() => setModalOpen(true)}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white"
        >
          Add Job
        </button>
        <Link
          href="/profiles"
          className="rounded-md border border-zinc-300 bg-white px-4 py-2 text-sm font-medium text-zinc-900"
        >
          Manage Profiles
        </Link>
        <Link
          href="/resumes"
          className="rounded-md border border-zinc-300 bg-white px-4 py-2 text-sm font-medium text-zinc-900"
        >
          Tailor Resumes
        </Link>
        <button
          type="button"
          onClick={refresh}
          className="rounded-md border border-zinc-300 bg-white px-4 py-2 text-sm font-medium text-zinc-700"
        >
          Refresh
        </button>
      </div>

      <p className="text-sm text-zinc-500">
        Review import history on the{" "}
        <Link href="/imports" className="underline underline-offset-2">
          Imports
        </Link>{" "}
        page, or open confirmed roles under{" "}
        <Link href="/jobs" className="underline underline-offset-2">
          Jobs
        </Link>
        .
      </p>

      <AddJobModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={(jobImport) => {
          setMessage(`Saved ${jobImport.source_type} import ${jobImport.id.slice(0, 8)}.`);
          refresh();
        }}
      />
    </section>
  );
}

function MetricCard({
  label,
  value,
  loading,
}: {
  label: string;
  value: number | string | undefined;
  loading: boolean;
}) {
  return (
    <div className="rounded-lg border border-zinc-200 bg-white px-4 py-5">
      <p className="text-xs font-medium uppercase tracking-wide text-zinc-500">{label}</p>
      <p className="mt-2 text-3xl font-semibold tabular-nums tracking-tight text-zinc-900">
        {loading ? "…" : (value ?? "—")}
      </p>
    </div>
  );
}
