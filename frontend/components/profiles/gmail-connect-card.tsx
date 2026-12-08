"use client";

import { useEffect, useState, useTransition } from "react";
import {
  connectGmail,
  disconnectGmail,
  getGmailStatus,
  listProfiles,
  type GmailStatus,
} from "@/lib/api";
import type { Profile } from "@/types/resume";

export function GmailConnectCard() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState("");
  const [status, setStatus] = useState<GmailStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const refreshStatus = (id: string) => {
    startTransition(() => {
      getGmailStatus(id)
        .then((next) => {
          setStatus(next);
          setError(null);
        })
        .catch((err: Error) => setError(err.message));
    });
  };

  useEffect(() => {
    startTransition(() => {
      listProfiles()
        .then((next) => {
          setProfiles(next);
          if (next[0]) setProfileId(next[0].id);
        })
        .catch((err: Error) => setError(err.message));
    });
  }, []);

  useEffect(() => {
    if (profileId) refreshStatus(profileId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profileId]);

  return (
    <section className="mt-8 space-y-4 rounded-lg border border-zinc-200 bg-white p-5">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Gmail job alerts</h2>
        <p className="mt-1 text-sm text-zinc-600">
          Connect a per-profile Gmail account via OAuth 2.0. Tokens stay in the OS keyring
          (`job-assistant-gmail-{"{profile_id}"}`), never in SQLite or project files.
        </p>
      </div>

      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p> : null}
      {message ? (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p>
      ) : null}

      <label className="block max-w-md text-sm">
        <span className="mb-1 block text-zinc-600">Profile</span>
        <select
          className="w-full rounded-md border border-zinc-300 px-3 py-2"
          value={profileId}
          onChange={(event) => setProfileId(event.target.value)}
        >
          {profiles.map((profile) => (
            <option key={profile.id} value={profile.id}>
              {profile.profile_name} — {profile.name}
            </option>
          ))}
        </select>
      </label>

      <div className="rounded-md border border-zinc-100 bg-zinc-50 px-3 py-3 text-sm text-zinc-700">
        {status?.connected ? (
          <>
            Connected as <strong>{status.email || "unknown"}</strong>
            {status.expiry ? <span className="text-zinc-500"> · token expiry {status.expiry}</span> : null}
          </>
        ) : (
          "Not connected"
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={!profileId || pending}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          onClick={() => {
            if (!profileId) return;
            startTransition(() => {
              connectGmail(profileId)
                .then((payload) => {
                  setMessage("Opening Google consent screen…");
                  window.open(payload.authorization_url, "_blank", "noopener,noreferrer");
                })
                .catch((err: Error) => setError(err.message));
            });
          }}
        >
          Connect Gmail
        </button>
        <button
          type="button"
          disabled={!profileId || pending || !status?.connected}
          className="rounded-md border border-zinc-300 bg-white px-4 py-2 text-sm disabled:opacity-50"
          onClick={() => profileId && refreshStatus(profileId)}
        >
          Refresh status
        </button>
        <button
          type="button"
          disabled={!profileId || pending || !status?.connected}
          className="rounded-md border border-red-300 px-4 py-2 text-sm text-red-700 disabled:opacity-50"
          onClick={() => {
            if (!profileId) return;
            startTransition(() => {
              disconnectGmail(profileId)
                .then((next) => {
                  setStatus(next);
                  setMessage("Gmail disconnected for this profile.");
                })
                .catch((err: Error) => setError(err.message));
            });
          }}
        >
          Disconnect
        </button>
      </div>
    </section>
  );
}
