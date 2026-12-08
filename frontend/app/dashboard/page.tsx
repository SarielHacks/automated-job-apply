import { DashboardImportsPanel } from "@/components/imports/dashboard-imports-panel";

export default function DashboardPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
      <p className="mt-2 max-w-2xl text-zinc-600">
        Local workspace for candidate profiles, resumes, jobs, and imports.
      </p>
      <DashboardImportsPanel />
    </section>
  );
}
