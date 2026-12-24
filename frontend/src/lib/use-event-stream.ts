"use client";

import { useEffect } from "react";
import { fetchEventSource } from "@microsoft/fetch-event-source";
import { useQueryClient } from "@tanstack/react-query";
import { tokens } from "./api";
import { useAuth } from "./auth";
import { useLiveBus } from "./live";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// One SSE connection → live-bus pills + targeted query invalidation.
// Native EventSource can't send Authorization headers (docs/frontend/02).
export function useEventStream() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const { setState, push } = useLiveBus();

  useEffect(() => {
    if (!me) return;
    const ac = new AbortController();
    setState("connecting");

    fetchEventSource(`${API_URL}/api/v1/events/stream`, {
      headers: { Authorization: `Bearer ${tokens.access}` },
      signal: ac.signal,
      onopen: async (res) => {
        if (res.ok) setState("live");
        else if (res.status === 401) throw new Error("sse-auth");
      },
      onmessage: (ev) => {
        try {
          const data = JSON.parse(ev.data);
          routeEvent(ev.event || data.event_kind || data.type, data, push, qc);
        } catch {
          /* keepalive / non-JSON frame */
        }
      },
      onerror: () => {
        setState("reconnecting");
        return 3000; // retry delay
      },
      onclose: () => setState("reconnecting"),
    }).catch(() => {});

    return () => {
      ac.abort();
      setState("offline");
    };
  }, [me?.id]); // eslint-disable-line react-hooks/exhaustive-deps
}

function routeEvent(
  kind: string,
  data: Record<string, unknown>,
  push: (k: string, l: string, href?: string) => void,
  qc: ReturnType<typeof useQueryClient>,
) {
  if (kind?.startsWith("case.")) {
    qc.invalidateQueries({ queryKey: ["cases"] });
    if (kind === "case.opened") push("case.opened", "1 new case", "/queue");
    if (data?.case_id) qc.invalidateQueries({ queryKey: ["case", data.case_id] });
  } else if (kind?.startsWith("journey.") || kind?.startsWith("event.")) {
    qc.invalidateQueries({ queryKey: ["journeys"] });
    if (data?.journey_id) qc.invalidateQueries({ queryKey: ["journey", data.journey_id] });
  } else if (kind?.startsWith("task.")) {
    qc.invalidateQueries({ queryKey: ["tasks"] });
  }
}
