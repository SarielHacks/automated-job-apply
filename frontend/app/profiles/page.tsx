import { GmailConnectCard } from "@/components/profiles/gmail-connect-card";
import { ProfileList } from "@/components/profiles/profile-list";

export default function ProfilesPage() {
  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Profiles</h1>
        <p className="mt-2 max-w-2xl text-zinc-600">
          Switch between independent candidate profiles. Resume uploads, Gmail OAuth, and parsed data stay
          isolated to the selected profile.
        </p>
      </div>
      <ProfileList />
      <GmailConnectCard />
    </section>
  );
}
