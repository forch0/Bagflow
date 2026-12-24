"use client";

import { useQuery } from "@tanstack/react-query";
import { get } from "./api";
import type { Page } from "./types";

export interface Station {
  id: string;
  airport_code: string;
  name: string;
  timezone: string;
}

export function useStations() {
  const q = useQuery({
    queryKey: ["stations"],
    queryFn: () => get<Page<Station>>("/stations"),
    staleTime: 300_000,
  });
  const byId = new Map((q.data?.items ?? []).map((s) => [s.id, s]));
  return { stations: q.data?.items ?? [], byId, code: (id?: string | null) => (id ? byId.get(id)?.airport_code ?? "?" : "—") };
}
