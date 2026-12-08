import { DiscoveryControlPanel } from "@/components/discovery/discovery-control-panel";

export default function DiscoveryPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Discovery &amp; Automation</h1>
      <p className="mt-2 max-w-2xl text-zinc-600">
        Configure per-profile search schedules, manage discovery sources, and inspect run logs.
        Live board crawling arrives in Milestone 2B.
      </p>
      <DiscoveryControlPanel />
    </section>
  );
}
