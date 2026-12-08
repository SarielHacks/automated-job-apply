"use client";

import { useSearchParams } from "next/navigation";
import { ResumeWorkspace } from "@/components/resumes/resume-workspace";

export function ResumesPageClient() {
  const searchParams = useSearchParams();
  const profileId = searchParams.get("profileId") ?? undefined;
  return <ResumeWorkspace initialProfileId={profileId} />;
}
