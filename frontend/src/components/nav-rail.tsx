"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";

const NAV = [
  { href: "/", label: "Ops", icon: "▦" },
  { href: "/queue", label: "Queue", icon: "≣" },
  { href: "/flights", label: "Flights", icon: "✈" },
  { href: "/analytics", label: "Analytics", icon: "◔" },
  { href: "/health", label: "Health", icon: "♡" },
  { href: "/admin", label: "Admin", icon: "⚙", capability: "admin:manage" },
];

export function NavRail() {
  const path = usePathname();
  const { me, logout, can } = useAuth();

  return (
    <nav className="flex w-12 flex-col items-center gap-1 border-r border-[var(--border)] bg-[var(--panel)] py-2">
      {NAV.filter((n) => !n.capability || can(n.capability) || me?.roles.some((r) => r.role === "ADMIN")).map(
        (n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link
              key={n.href}
              href={n.href}
              title={n.label}
              className={`flex h-9 w-9 items-center justify-center rounded text-base transition-colors ${
                active
                  ? "bg-[var(--hover)] text-foreground"
                  : "text-[var(--muted)] hover:bg-[var(--hover)] hover:text-foreground"
              }`}
            >
              {n.icon}
            </Link>
          );
        },
      )}
      <div className="mt-auto flex flex-col items-center gap-1">
        <span className="text-[10px] text-[var(--muted)]" title={me?.email}>
          {me?.display_name?.split(" ").map((w) => w[0]).join("") ?? "…"}
        </span>
        <button
          onClick={logout}
          title="Sign out"
          className="flex h-9 w-9 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--hover)] hover:text-foreground"
        >
          ⏻
        </button>
      </div>
    </nav>
  );
}
