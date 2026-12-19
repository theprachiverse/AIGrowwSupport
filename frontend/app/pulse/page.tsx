"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Skeleton } from "@/components/ui";
import { fetchWeeklyRuns } from "@/lib/api";
import { defaultPulseWeek } from "@/lib/pulse";

/** /pulse opens the newest run (or last week when there is none yet); the week is never hard-coded. */
export default function PulseIndexPage() {
  const router = useRouter();
  useEffect(() => {
    let cancelled = false;
    fetchWeeklyRuns()
      .then((runs) => !cancelled && router.replace(`/pulse/${defaultPulseWeek(runs)}`))
      .catch(() => !cancelled && router.replace(`/pulse/${defaultPulseWeek([])}`)); // the week page shows the error itself
    return () => {
      cancelled = true;
    };
  }, [router]);
  return <Skeleton className="h-40 w-full" />;
}
