import type { PriorityTier } from "@/lib/api";

const TIER_LABELS: Record<string, string> = {
  very_high: "Very High",
  high: "High",
  medium: "Medium",
  lower: "Lower",
};

const TIER_STYLES: Record<string, string> = {
  very_high: "bg-emerald-100 text-emerald-900 ring-emerald-300",
  high: "bg-sky-100 text-sky-900 ring-sky-300",
  medium: "bg-amber-100 text-amber-900 ring-amber-300",
  lower: "bg-zinc-100 text-zinc-700 ring-zinc-300",
};

export function priorityTierLabel(tier?: string | null): string {
  if (!tier) return "Unranked";
  return TIER_LABELS[tier] ?? tier;
}

export function PriorityTierBadge({
  tier,
  score,
}: {
  tier?: PriorityTier | string | null;
  score?: number | null;
}) {
  const key = tier ?? "lower";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${
        TIER_STYLES[key] ?? TIER_STYLES.lower
      }`}
    >
      {priorityTierLabel(tier)}
      {typeof score === "number" ? <span className="opacity-80">· {score.toFixed(1)}</span> : null}
    </span>
  );
}

export function ApplicantCountBadge({
  count,
  isEstimate = true,
}: {
  count?: number | null;
  isEstimate?: boolean | null;
}) {
  if (count == null) {
    return (
      <span className="inline-flex rounded-md bg-zinc-50 px-2 py-0.5 text-xs text-zinc-500 ring-1 ring-inset ring-zinc-200">
        Applicants unknown
      </span>
    );
  }
  return (
    <span className="inline-flex rounded-md bg-violet-50 px-2 py-0.5 text-xs text-violet-900 ring-1 ring-inset ring-violet-200">
      {isEstimate ? `~${count} applicants (est.)` : `${count} applicants`}
    </span>
  );
}
