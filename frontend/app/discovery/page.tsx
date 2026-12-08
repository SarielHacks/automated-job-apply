import { DiscoveryControlPanel } from "@/components/discovery/discovery-control-panel";

export default function DiscoveryPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Automation Control Center</h1>
      <p className="mt-2 max-w-2xl text-zinc-600">
        Per-profile discovery schedules, search rules, ATS/portal/Gmail sources, and execution history
        for dual-profile automation (DevOps/Cloud and Cybersecurity/VAPT).
      </p>
      <DiscoveryControlPanel />
    </section>
  );
}
