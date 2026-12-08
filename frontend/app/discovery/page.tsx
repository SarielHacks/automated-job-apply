import { DiscoveryControlPanel } from "@/components/discovery/discovery-control-panel";

export default function DiscoveryPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Discovery &amp; Automation</h1>
      <p className="mt-2 max-w-2xl text-zinc-600">
        Configure per-profile search schedules, manage ATS/portal discovery sources, run discovery,
        and inspect fetched / new / duplicate counts in the run log.
      </p>
      <DiscoveryControlPanel />
    </section>
  );
}
