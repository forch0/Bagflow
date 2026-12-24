import type { ReactNode } from "react";
import { AppShell } from "@/components/app-shell";

// Everything under (app) is auth-gated, client-fetched ops surface — navigations
// can never be instant (no prefetchable shell), so opt the whole group out of
// instant-navigation validation rather than chase Suspense for runtime values.
export const instant = false;

export default function AppLayout({ children }: { children: ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
