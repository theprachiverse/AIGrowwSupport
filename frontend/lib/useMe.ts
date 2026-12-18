"use client";

import { useEffect, useState } from "react";
import { fetchMe } from "@/lib/api";
import type { MeResponse } from "@/lib/types";

/**
 * The signed-in user's role as the API sees it (the allow-list is the authority). `null` while loading or if the call
 * fails; callers should treat that as "not an approver": the API refuses the action either way.
 */
export function useMe(enabled = true): MeResponse | null {
  const [me, setMe] = useState<MeResponse | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    fetchMe()
      .then((m) => active && setMe(m))
      .catch(() => active && setMe(null));
    return () => {
      active = false;
    };
  }, [enabled]);
  return me;
}
