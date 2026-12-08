"use client";

import { useState } from "react";
import Link from "next/link";
import { AddJobModal } from "@/components/imports/add-job-modal";

export function DashboardImportsPanel() {
  const [modalOpen, setModalOpen] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  return (
    <section className="mt-8 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-zinc-200 bg-white px-5 py-6">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Manual job import</h2>
          <p className="mt-1 max-w-xl text-sm text-zinc-600">
            Capture screenshots, ATS URLs, or pasted descriptions. Imports stay unconfirmed until later review.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setModalOpen(true)}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white"
        >
          Add Job
        </button>
      </div>
      {message ? <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p> : null}
      <p className="text-sm text-zinc-500">
        Review import history on the{" "}
        <Link href="/imports" className="underline underline-offset-2">
          Imports
        </Link>{" "}
        page.
      </p>
      <AddJobModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={(jobImport) => {
          setMessage(`Saved ${jobImport.source_type} import ${jobImport.id.slice(0, 8)}.`);
        }}
      />
    </section>
  );
}
