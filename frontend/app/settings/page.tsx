import { GeminiSettingsCard } from "@/components/settings/gemini-settings-card";

export default function SettingsPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <p className="mt-2 max-w-2xl text-zinc-600">
        Gemini API keys belong in the operating system keyring, not in project files.
      </p>
      <GeminiSettingsCard />
    </section>
  );
}
