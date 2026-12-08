"use client";

import Link from "next/link";
import { useEffect, useState, useTransition } from "react";
import { listProfiles } from "@/lib/api";
import type { Profile } from "@/types/resume";

export function ProfileList() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  useEffect(() => {
    startTransition(async () => {
      try {
        setProfiles(await listProfiles());
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load profiles");
      }
    });
  }, []);

  if (error) {
    return <p className="text-sm text-red-700">{error}</p>;
  }

  if (pending && profiles.length === 0) {
    return <p className="text-sm text-zinc-500">Loading profiles…</p>;
  }

  if (profiles.length === 0) {
    return <p className="text-sm text-zinc-500">No active profiles found.</p>;
  }

  return (
    <ul className="divide-y divide-zinc-200 rounded-md border border-zinc-200 bg-white">
      {profiles.map((profile) => (
        <li key={profile.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <div className="font-medium text-zinc-900">{profile.profile_name}</div>
            <div className="text-sm text-zinc-600">{profile.name}</div>
            <div className="mt-1 text-xs text-zinc-500">
              {profile.target_roles.join(" · ") || "No target roles"}
            </div>
          </div>
          <Link
            href={`/resumes?profileId=${profile.id}`}
            className="rounded-md bg-zinc-900 px-3 py-1.5 text-sm text-white"
          >
            Manage resumes
          </Link>
        </li>
      ))}
    </ul>
  );
}
