import { DashboardOverview } from "@/components/dashboard/dashboard-overview";

export default function DashboardPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
      <p className="mt-2 max-w-2xl text-zinc-600">
        Live workspace overview for profiles, canonical jobs, priority opportunities, discovery
        schedules, and pending imports.
      </p>
      <DashboardOverview />
    </section>
  );
}
