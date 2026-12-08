"use client";

import Link from "next/link";
import { Fragment, useEffect, useMemo, useState, useTransition } from "react";
import {
  createDiscoverySource,
  deleteDiscoverySource,
  getGmailStatus,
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
  type GmailStatus,
} from "@/lib/api";
import type { DiscoveryRunLog, DiscoverySource, ProfileSearchConfig } from "@/types/discovery";
import type { Profile } from "@/types/resume";
import { ChipEditor } from "@/components/discovery/chip-editor";

const SOURCE_TYPES = [
  { value: "greenhouse_board", label: "Greenhouse board" },
  { value: "lever_board", label: "Lever board" },
  { value: "ashby_board", label: "Ashby board" },
  { value: "portal_feed", label: "Portal feed" },
  { value: "gmail_alerts", label: "Gmail alerts" },
] as const;

const WORK_MODE_OPTIONS = ["remote", "hybrid", "onsite"] as const;

function fmt(value: string | null | undefined): string {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleString();
  } catch {
    return value;
  }
}

function durationLabel(log: DiscoveryRunLog): string {
  if (!log.finished_at) return "—";
  const start = Date.parse(log.started_at);
  const end = Date.parse(log.finished_at);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return "—";
  const seconds = Math.round((end - start) / 1000);
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function schedulerStatus(config: ProfileSearchConfig | null): {
  label: "Active" | "Paused" | "Stopped";
  className: string;
} {
  if (!config || !config.is_enabled) {
    return { label: "Stopped", className: "bg-zinc-100 text-zinc-700 ring-zinc-300" };
  }
  if (config.is_paused) {
    return { label: "Paused", className: "bg-amber-100 text-amber-900 ring-amber-300" };
  }
  return { label: "Active", className: "bg-emerald-100 text-emerald-900 ring-emerald-300" };
}

function statusBadge(status: string): string {
  switch (status) {
    case "completed":
      return "bg-emerald-100 text-emerald-900 ring-emerald-300";
    case "partial_error":
      return "bg-amber-100 text-amber-900 ring-amber-300";
    case "failed":
      return "bg-red-100 text-red-800 ring-red-300";
    case "running":
      return "bg-sky-100 text-sky-900 ring-sky-300";
    default:
      return "bg-zinc-100 text-zinc-700 ring-zinc-300";
  }
}

export function DiscoveryControlPanel() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState<string>("");
  const [config, setConfig] = useState<ProfileSearchConfig | null>(null);
  const [sources, setSources] = useState<DiscoverySource[]>([]);
  const [logs, setLogs] = useState<DiscoveryRunLog[]>([]);
  const [gmailStatus, setGmailStatus] = useState<GmailStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const [runningNow, setRunningNow] = useState(false);

  const [keywords, setKeywords] = useState<string[]>([]);
  const [locations, setLocations] = useState<string[]>([]);
  const [workModes, setWorkModes] = useState<string[]>(["remote", "hybrid", "onsite"]);
  const [intervalPreset, setIntervalPreset] = useState<"30" | "60" | "custom">("60");
  const [customInterval, setCustomInterval] = useState("45");
  const [minScore, setMinScore] = useState(50);

  const [sourceType, setSourceType] = useState<(typeof SOURCE_TYPES)[number]["value"]>("ashby_board");
  const [sourceName, setSourceName] = useState("");
  const [sourceIdentifier, setSourceIdentifier] = useState("");
  const [editingSourceId, setEditingSourceId] = useState<string | null>(null);

  const [logStatusFilter, setLogStatusFilter] = useState<string>("all");
  const [expandedLogId, setExpandedLogId] = useState<string | null>(null);

  const status = schedulerStatus(config);
  const filteredLogs = useMemo(() => {
    if (logStatusFilter === "all") return logs;
    return logs.filter((log) => log.status === logStatusFilter);
  }, [logs, logStatusFilter]);

  const refreshProfile = (id: string) => {
    startTransition(() => {
      Promise.all([getProfileSearchConfig(id), listDiscoveryLogs(id), getGmailStatus(id)])
        .then(([nextConfig, nextLogs, nextGmail]) => {
          setConfig(nextConfig);
          setLogs(nextLogs);
          setGmailStatus(nextGmail);
          setKeywords(nextConfig.keywords);
          setLocations(nextConfig.locations);
          setWorkModes(nextConfig.work_modes.length ? nextConfig.work_modes : ["remote"]);
          setMinScore(nextConfig.min_match_score);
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
          if (nextProfiles[0]) setProfileId(nextProfiles[0].id);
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
        keywords,
        locations,
        work_modes: workModes,
        interval_minutes: intervalMinutes,
        min_match_score: Number(minScore),
      })
        .then((next) => {
          setConfig(next);
          setMessage("Search profile rules saved.");
        })
        .catch((err: Error) => setError(err.message));
    });
  };

  const runControl = (action: "start" | "pause" | "resume" | "stop" | "run") => {
    if (!profileId) return;
    if (action === "run") setRunningNow(true);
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
            `Discovery ${log.status}: fetched ${log.jobs_fetched}, new ${log.jobs_new}, duplicates ${log.jobs_duplicate}.`,
          );
          const [nextConfig, nextLogs] = await Promise.all([
            getProfileSearchConfig(profileId),
            listDiscoveryLogs(profileId),
          ]);
          setConfig(nextConfig);
          setLogs(nextLogs);
          setExpandedLogId(log.id);
        } else {
          setConfig(result as ProfileSearchConfig);
          setMessage(`Scheduler ${action} applied.`);
        }
      })
        .catch((err: Error) => setError(err.message))
        .finally(() => {
          if (action === "run") setRunningNow(false);
        });
    });
  };

  const saveSource = () => {
    startTransition(() => {
      const payload = {
        source_type: sourceType,
        name: sourceName.trim(),
        identifier: sourceIdentifier.trim(),
        is_active: true,
      };
      const op = editingSourceId
        ? updateDiscoverySource(editingSourceId, {
            name: payload.name,
            identifier: payload.identifier,
          })
        : createDiscoverySource(payload);

      op.then(async () => {
        setSources(await listDiscoverySources());
        setSourceName("");
        setSourceIdentifier("");
        setEditingSourceId(null);
        setMessage(editingSourceId ? "Discovery source updated." : "Discovery source added.");
      }).catch((err: Error) => setError(err.message));
    });
  };

  const selectedProfile = profiles.find((profile) => profile.id === profileId);

  return (
    <div className="mt-8 space-y-8">
      {error ? <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p> : null}
      {message ? (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</p>
      ) : null}

      <section className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold tracking-tight">Profile scheduler</h2>
            <p className="mt-1 text-sm text-zinc-600">
              Control Center for dual profiles (e.g. Godson — DevOps/Cloud; Jeslin — Cybersecurity/VAPT).
            </p>
          </div>
          <span
            className={`inline-flex rounded-md px-2.5 py-1 text-xs font-semibold ring-1 ring-inset ${status.className}`}
          >
            {status.label}
          </span>
        </div>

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
          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-md bg-zinc-50 px-3 py-2">
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Interval</dt>
              <dd className="text-sm font-medium">{config.interval_minutes} min</dd>
            </div>
            <div className="rounded-md bg-zinc-50 px-3 py-2">
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Last run</dt>
              <dd className="text-sm font-medium">{fmt(config.last_run_at)}</dd>
            </div>
            <div className="rounded-md bg-zinc-50 px-3 py-2">
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Next run</dt>
              <dd className="text-sm font-medium">{fmt(config.next_run_at)}</dd>
            </div>
            <div className="rounded-md bg-zinc-50 px-3 py-2">
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Gmail</dt>
              <dd className="text-sm font-medium">
                {gmailStatus?.connected ? gmailStatus.email ?? "Connected" : "Not connected"}
              </dd>
            </div>
          </dl>
        ) : null}

        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Interval</span>
            <select
              className="rounded-md border border-zinc-300 px-3 py-2"
              value={intervalPreset}
              onChange={(e) => setIntervalPreset(e.target.value as "30" | "60" | "custom")}
            >
              <option value="30">30 minutes</option>
              <option value="60">60 minutes</option>
              <option value="custom">Custom minutes</option>
            </select>
          </label>
          {intervalPreset === "custom" ? (
            <label className="block text-sm">
              <span className="mb-1 block text-zinc-600">Custom (≥ 15)</span>
              <input
                type="number"
                min={15}
                className="w-28 rounded-md border border-zinc-300 px-3 py-2"
                value={customInterval}
                onChange={(e) => setCustomInterval(e.target.value)}
              />
            </label>
          ) : null}
          <button
            type="button"
            onClick={saveConfig}
            disabled={!profileId || pending}
            className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm disabled:opacity-50"
          >
            Save interval
          </button>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="rounded-md bg-zinc-900 px-3 py-2 text-sm text-white disabled:opacity-50"
            onClick={() => runControl("start")}
            disabled={!profileId || pending}
          >
            Start
          </button>
          <button
            type="button"
            className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm disabled:opacity-50"
            onClick={() => runControl("pause")}
            disabled={!profileId || pending}
          >
            Pause
          </button>
          <button
            type="button"
            className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm disabled:opacity-50"
            onClick={() => runControl("resume")}
            disabled={!profileId || pending}
          >
            Resume
          </button>
          <button
            type="button"
            className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm disabled:opacity-50"
            onClick={() => runControl("stop")}
            disabled={!profileId || pending}
          >
            Stop
          </button>
          <button
            type="button"
            className="rounded-md border border-emerald-600 bg-emerald-50 px-4 py-2 text-sm font-semibold text-emerald-900 disabled:opacity-50"
            onClick={() => runControl("run")}
            disabled={!profileId || pending || runningNow}
          >
            {runningNow ? "Running discovery…" : "Run Discovery Now"}
          </button>
        </div>
        {runningNow ? (
          <p className="text-sm text-emerald-800">
            Fetching active sources for {selectedProfile?.profile_name ?? "profile"}… filtering,
            deduping, and scoring.
          </p>
        ) : null}
      </section>

      <section className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Search profile rules</h2>
        <div className="grid gap-4 md:grid-cols-2">
          <ChipEditor
            label="Keywords"
            values={keywords}
            onChange={setKeywords}
            placeholder="Add keyword"
            suggestions={["DevOps", "Kubernetes", "VAPT", "Cybersecurity"]}
          />
          <ChipEditor
            label="Locations"
            values={locations}
            onChange={setLocations}
            placeholder="Add location"
            suggestions={["Remote", "Bangalore", "Kochi"]}
          />
          <div>
            <span className="mb-1 block text-sm text-zinc-600">Work modes</span>
            <div className="flex flex-wrap gap-2">
              {WORK_MODE_OPTIONS.map((mode) => {
                const active = workModes.includes(mode);
                return (
                  <button
                    key={mode}
                    type="button"
                    onClick={() =>
                      setWorkModes(
                        active ? workModes.filter((item) => item !== mode) : [...workModes, mode],
                      )
                    }
                    className={`rounded-md px-3 py-1.5 text-sm ring-1 ring-inset ${
                      active
                        ? "bg-zinc-900 text-white ring-zinc-900"
                        : "bg-white text-zinc-700 ring-zinc-300"
                    }`}
                  >
                    {mode}
                  </button>
                );
              })}
            </div>
          </div>
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Min match score ({minScore})</span>
            <input
              type="range"
              min={0}
              max={100}
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
              className="w-full"
            />
            <input
              type="number"
              min={0}
              max={100}
              className="mt-2 w-24 rounded-md border border-zinc-300 px-3 py-2"
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
            />
          </label>
        </div>
        <button
          type="button"
          onClick={saveConfig}
          disabled={!profileId || pending}
          className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Save search rules
        </button>
      </section>

      <section className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5">
        <h2 className="text-lg font-semibold tracking-tight">Discovery sources manager</h2>
        <div className="grid gap-3 md:grid-cols-3">
          <label className="block text-sm">
            <span className="mb-1 block text-zinc-600">Type</span>
            <select
              className="w-full rounded-md border border-zinc-300 px-3 py-2"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as typeof sourceType)}
              disabled={Boolean(editingSourceId)}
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
              placeholder="board slug / feed URL / gmail query"
            />
          </label>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={saveSource}
            disabled={pending || !sourceName.trim() || !sourceIdentifier.trim()}
            className="rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {editingSourceId ? "Update source" : "Add source"}
          </button>
          {editingSourceId ? (
            <button
              type="button"
              className="rounded-md border border-zinc-300 px-3 py-2 text-sm"
              onClick={() => {
                setEditingSourceId(null);
                setSourceName("");
                setSourceIdentifier("");
              }}
            >
              Cancel edit
            </button>
          ) : null}
        </div>
        <ul className="divide-y divide-zinc-200 rounded-md border border-zinc-200">
          {sources.length === 0 ? (
            <li className="px-4 py-3 text-sm text-zinc-500">No discovery sources yet.</li>
          ) : (
            sources.map((source) => (
              <li key={source.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div>
                  <div className="font-medium text-zinc-900">{source.name}</div>
                  <div className="text-xs text-zinc-500">
                    {source.source_type} · {source.identifier} ·{" "}
                    {source.is_active ? "active" : "inactive"}
                  </div>
                  {source.source_type === "gmail_alerts" ? (
                    <div className="mt-1 text-xs">
                      {gmailStatus?.connected ? (
                        <span className="text-emerald-700">
                          Gmail connected ({gmailStatus.email ?? "ready"})
                        </span>
                      ) : (
                        <span className="text-amber-800">
                          Gmail disconnected —{" "}
                          <Link href="/profiles" className="underline underline-offset-2">
                            connect on Profiles
                          </Link>
                        </span>
                      )}
                    </div>
                  ) : null}
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm"
                    onClick={() => {
                      setEditingSourceId(source.id);
                      setSourceType(source.source_type as typeof sourceType);
                      setSourceName(source.name);
                      setSourceIdentifier(source.identifier);
                    }}
                  >
                    Edit
                  </button>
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
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold tracking-tight">Execution history</h2>
          <label className="text-sm text-zinc-600">
            Status{" "}
            <select
              className="ml-2 rounded-md border border-zinc-300 px-2 py-1"
              value={logStatusFilter}
              onChange={(e) => setLogStatusFilter(e.target.value)}
            >
              <option value="all">All</option>
              <option value="completed">Completed</option>
              <option value="partial_error">Partial error</option>
              <option value="failed">Failed</option>
              <option value="running">Running</option>
            </select>
          </label>
        </div>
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
                <th className="px-2 py-2">Duration</th>
                <th className="px-2 py-2">Details</th>
              </tr>
            </thead>
            <tbody>
              {filteredLogs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-2 py-3 text-zinc-500">
                    No runs yet for this profile.
                  </td>
                </tr>
              ) : (
                filteredLogs.map((log) => (
                  <Fragment key={log.id}>
                    <tr className="border-b border-zinc-100 align-top">
                      <td className="px-2 py-2">{fmt(log.started_at)}</td>
                      <td className="px-2 py-2">{log.trigger_type}</td>
                      <td className="px-2 py-2">
                        <span
                          className={`inline-flex rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${statusBadge(log.status)}`}
                        >
                          {log.status}
                        </span>
                      </td>
                      <td className="px-2 py-2">{log.jobs_fetched}</td>
                      <td className="px-2 py-2">{log.jobs_new}</td>
                      <td className="px-2 py-2">{log.jobs_duplicate}</td>
                      <td className="px-2 py-2">{durationLabel(log)}</td>
                      <td className="px-2 py-2">
                        <button
                          type="button"
                          className="text-xs text-sky-700 underline disabled:text-zinc-400"
                          disabled={!log.error_message}
                          onClick={() =>
                            setExpandedLogId((current) => (current === log.id ? null : log.id))
                          }
                        >
                          {log.error_message
                            ? expandedLogId === log.id
                              ? "Hide error"
                              : "Show error"
                            : "—"}
                        </button>
                      </td>
                    </tr>
                    {expandedLogId === log.id && log.error_message ? (
                      <tr className="border-b border-zinc-100 bg-amber-50/60">
                        <td colSpan={8} className="px-3 py-3 text-xs whitespace-pre-wrap text-amber-950">
                          {log.error_message}
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
