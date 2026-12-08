"use client";

import { useEffect, useState, useTransition } from "react";
import {
  createDiscoverySource,
  deleteDiscoverySource,
  getProfileSearchConfig,
  listDiscoveryLogs,
  listDiscoverySources,
  listProfiles,
  pauseProfileScheduler,
  resumeProfileScheduler,
  runDiscoveryNow,
  startProfileScheduler,
  stopProfileScheduler,
  updateDiscoverySource,
  updateProfileSearchConfig,
} from "@/lib/api";
import type { DiscoveryRunLog, DiscoverySource, ProfileSearchConfig } from "@/types/discovery";
import type { Profile } from "@/types/resume";

const SOURCE_TYPES = [
  { value: "greenhouse_board", label: "Greenhouse board" },
  { value: "lever_board", label: "Lever board" },
  { value: "ashby_board", label: "Ashby board" },
  { value: "portal_feed", label: "Portal feed" },
  { value: "gmail_alerts", label: "Gmail alerts" },
] as const;

function csv(value: string): string[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
}

function fmt(value: string | null | undefined): string {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleString();
  } catch {
    return value;
  }
}

export function DiscoveryControlPanel() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState<string>("");
  const [config, setConfig] = useState<ProfileSearchConfig | null>(null);
  const [sources, setSources] = useState<DiscoverySource[]>([]);
  const [logs, setLogs] = useState<DiscoveryRunLog[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const [keywords, setKeywords] = useState("");
  const [locations, setLocations] = useState("");
  const [workModes, setWorkModes] = useState("remote,hybrid,onsite");
  const [intervalPreset, setIntervalPreset] = useState<"30" | "60" | "custom">("60");
  const [customInterval, setCustomInterval] = useState("45");
  const [minScore, setMinScore] = useState("50");

  const [sourceType, setSourceType] = useState<(typeof SOURCE_TYPES)[number]["value"]>("ashby_board");
  const [sourceName, setSourceName] = useState("");
  const [sourceIdentifier, setSourceIdentifier] = useState("");

  const refreshProfile = (id: string) => {
    startTransition(() => {
      Promise.all([getProfileSearchConfig(id), listDiscoveryLogs(id)])
        .then(([nextConfig, nextLogs]) => {
          setConfig(nextConfig);
          setLogs(nextLogs);
          setKeywords(nextConfig.keywords.join(", "));
          setLocations(nextConfig.locations.join(", "));
          setWorkModes(nextConfig.work_modes.join(", "));
          setMinScore(String(nextConfig.min_match_score));
          if (nextConfig.interval_minutes === 30) setIntervalPreset("30");
          else if (nextConfig.interval_minutes === 60) setIntervalPreset("60");
          else {
            setIntervalPreset("custom");
            setCustomInterval(String(nextConfig.interval_minutes));
          }
          setError(null);
        })
        .catch((err: Error) => setError(err.message));
    });
  };

  useEffect(() => {
    startTransition(() => {
      Promise.all([listProfiles(), listDiscoverySources()])
        .then(([nextProfiles, nextSources]) => {
          setProfiles(nextProfiles);
          setSources(nextSources);
          if (nextProfiles[0]) {
            setProfileId(nextProfiles[0].id);
          }
        })
        .catch((err: Error) => setError(err.message));
    });
  }, []);

  useEffect(() => {
    if (profileId) refreshProfile(profileId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profileId]);

  const intervalMinutes =
    intervalPreset === "custom" ? Number(customInterval || 60) : Number(intervalPreset);

  const saveConfig = () => {
    if (!profileId) return;
    startTransition(() => {
      updateProfileSearchConfig(profileId, {
        keywords: csv(keywords),
        locations: csv(locations),
        work_modes: csv(workModes),
        interval_minutes: intervalMinutes,
        min_match_score: Number(minScore),
      })
        .then((next) => {
          setConfig(next);
          setMessage("Search config saved.");
        })
        .catch((err: Error) => setError(err.message));
    });
  };

  const runControl = (action: "start" | "pause" | "resume" | "stop" | "run") => {
    if (!profileId) return;
    startTransition(() => {
      const op =
        action === "start"
          ? startProfileScheduler(profileId)
          : action === "pause"
            ? pauseProfileScheduler(profileId)
            : action === "resume"
              ? resumeProfileScheduler(profileId)
              : action === "stop"
                ? stopProfileScheduler(profileId)
                : runDiscoveryNow(profileId);

      op.then(async (result) => {
        if (action === "run") {
          const log = result as DiscoveryRunLog;
          setMessage(
            `Run ${log.status}: fetched ${log.jobs_fetched}, new ${log.jobs_new}, duplicates ${log.jobs_duplicate}.`,
          );
          const [nextConfig, nextLogs] = await Promise.all([
            getProfileSearchConfig(profileId),
            listDiscoveryLogs(profileId),
          ]);
          setConfig(nextConfig);
          setLogs(nextLogs);
        } else {
          setConfig(result as ProfileSearchConfig);
          setMessage(`Scheduler ${action} applied.`);
        }
      }).catch((err: Error) => setError(err.message));
    });
  };

  const addSource = () => {
    startTransition(() => {
      createDiscoverySource({
        source_type: sourceType,
        name: sourceName.trim(),
        identifier: sourceIdentifier.trim(),
        is_active: true,
      })
        .then(async () => {
          setSources(await listDiscoverySources());
          setSourceName("");
          setSourceIdentifier("");
          setMessage("Discovery source added.");
        })
        .catch((err: Error) => setError(err.message));
    });
  };

  return (
    <div className="mt-8 space-y-8">
      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p> : null}
      {message ? (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p>
      ) : null}

      <section className="space-y-3 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Profile</h2>
        <select
          className="w-full max-w-md rounded-md border border-zinc-300 px-3 py-2 text-sm"
          value={profileId}
          onChange={(event) => setProfileId(event.target.value)}
        >
          {profiles.length === 0 ? <option value="">No profiles</option> : null}
          {profiles.map((profile) => (
            <option key={profile.id} value={profile.id}>
              {profile.profile_name} — {profile.name}
            </option>
          ))}
        </select>
        {config ? (
          <p className="text-sm text-zinc-600">
            Enabled: {config.is_enabled ? "yes" : "no"} · Paused: {config.is_paused ? "yes" : "no"} ·
            Last run: {fmt(config.last_run_at)} · Next run: {fmt(config.next_run_at)}
          </p>
        ) : null}
      </section>

      <section className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Search configuration</h2>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Keywords (comma-separated)</span>
            <input
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={keywords}
              onChange={(e) => setKeywords(e.target.value)}
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Locations (comma-separated)</span>
            <input
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={locations}
              onChange={(e) => setLocations(e.target.value)}
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Work modes</span>
            <input
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={workModes}
              onChange={(e) => setWorkModes(e.target.value)}
              placeholder="remote,hybrid,onsite"
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Min match score</span>
            <input
              type="number"
              min={0}
              max={100}
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={minScore}
              onChange={(e) => setMinScore(e.target.value)}
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Interval</span>
            <select
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={intervalPreset}
              onChange={(e) => setIntervalPreset(e.target.value as "30" | "60" | "custom")}
            >
              <option value="30">30 minutes</option>
              <option value="60">60 minutes</option>
              <option value="custom">Custom</option>
            </select>
          </label>
          {intervalPreset === "custom" ? (
            <label className="block text-sm">
              <span className="mb-1 block text-zinc-600">Custom minutes (≥ 15)</span>
              <input
                type="number"
                min={15}
                className="w-full rounded-md border border-zinc-300 px-3 py-2"
                value={customInterval}
                onChange={(e) => setCustomInterval(e.target.value)}
              />
            </label>
          ) : null}
        </div>
        <button
          type="button"
          onClick={saveConfig}
          disabled={!profileId || pending}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Save search config
        </button>
      </section>

      <section className="space-y-3 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Scheduler controls</h2>
        <p className="text-sm text-zinc-600">
          Run Now fetches active Greenhouse / Lever / Ashby boards and portal feeds, filters by your
          search config, dedupes into canonical jobs, and writes evaluation + run-log counts. Gmail
          alerts arrive in Milestone 2C.
        </p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="rounded-md bg-zinc-900 px-3 py-2 text-sm text-white" onClick={() => runControl("start")} disabled={!profileId || pending}>
            Start
          </button>
          <button type="button" className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm" onClick={() => runControl("pause")} disabled={!profileId || pending}>
            Pause
          </button>
          <button type="button" className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm" onClick={() => runControl("resume")} disabled={!profileId || pending}>
            Resume
          </button>
          <button type="button" className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm" onClick={() => runControl("stop")} disabled={!profileId || pending}>
            Stop
          </button>
          <button type="button" className="rounded-md border border-emerald-600 bg-emerald-50 px-3 py-2 text-sm text-emerald-900" onClick={() => runControl("run")} disabled={!profileId || pending}>
            Run Now
          </button>
        </div>
      </section>

      <section className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Discovery sources</h2>
        <div className="grid gap-3 md:grid-cols-3">
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Type</span>
            <select
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as typeof sourceType)}
            >
              {SOURCE_TYPES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Name</span>
            <input
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              placeholder="Ashby - Linear"
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Identifier</span>
            <input
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={sourceIdentifier}
              onChange={(e) => setSourceIdentifier(e.target.value)}
              placeholder="board slug / feed URL / gmail filter"
            />
          </label>
        </div>
        <button
          type="button"
          onClick={addSource}
          disabled={pending || !sourceName.trim() || !sourceIdentifier.trim()}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Add source
        </button>
        <ul className="divide-y divide-zinc-200 rounded-md border border-zinc-200">
          {sources.length === 0 ? (
            <li className="px-4 py-3 text-sm text-zinc-500">No discovery sources yet.</li>
          ) : (
            sources.map((source) => (
              <li key={source.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div>
                  <div className="font-medium text-zinc-900">{source.name}</div>
                  <div className="text-xs text-zinc-500">
                    {source.source_type} · {source.identifier} · {source.is_active ? "active" : "inactive"}
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm"
                    onClick={() => {
                      startTransition(() => {
                        updateDiscoverySource(source.id, { is_active: !source.is_active })
                          .then(async () => setSources(await listDiscoverySources()))
                          .catch((err: Error) => setError(err.message));
                      });
                    }}
                  >
                    {source.is_active ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    className="rounded-md border border-red-300 px-3 py-1.5 text-sm text-red-700"
                    onClick={() => {
                      startTransition(() => {
                        deleteDiscoverySource(source.id)
                          .then(async () => setSources(await listDiscoverySources()))
                          .catch((err: Error) => setError(err.message));
                      });
                    }}
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))
          )}
        </ul>
      </section>

      <section className="space-y-3 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Discovery run logs</h2>
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="border-b border-zinc-200 text-xs uppercase tracking-wide text-zinc-500">
              <tr>
                <th className="px-2 py-2">Started</th>
                <th className="px-2 py-2">Trigger</th>
                <th className="px-2 py-2">Status</th>
                <th className="px-2 py-2">Fetched</th>
                <th className="px-2 py-2">New</th>
                <th className="px-2 py-2">Dupes</th>
              </tr>
            </thead>
            <tbody>
              {logs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-2 py-3 text-zinc-500">
                    No runs yet for this profile.
                  </td>
                </tr>
              ) : (
                logs.map((log) => (
                  <tr key={log.id} className="border-b border-zinc-100">
                    <td className="px-2 py-2">{fmt(log.started_at)}</td>
                    <td className="px-2 py-2">{log.trigger_type}</td>
                    <td className="px-2 py-2">{log.status}</td>
                    <td className="px-2 py-2">{log.jobs_fetched}</td>
                    <td className="px-2 py-2">{log.jobs_new}</td>
                    <td className="px-2 py-2">{log.jobs_duplicate}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
