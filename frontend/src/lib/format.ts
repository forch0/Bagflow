// Time helpers — all ops times dual-render UTC + station-local (docs §9).
// Native Intl covers tz conversion; no date library.

export function utc(iso: string | null | undefined, withSeconds = true): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    hour: "2-digit",
    minute: "2-digit",
    ...(withSeconds ? { second: "2-digit" } : {}),
    hour12: false,
  }).format(d);
}

export function utcDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return (
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "UTC",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    }).format(d) + " UTC"
  );
}

export function stationLocal(iso: string | null | undefined, timeZone = "Europe/London"): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(iso));
}

export function minutesAgo(iso: string | null | undefined): number | null {
  if (!iso) return null;
  return Math.round((Date.now() - new Date(iso).getTime()) / 60000);
}

export function rel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
  const abs = Math.abs(s);
  if (abs < 60) return s >= 0 ? `${abs}s` : `${abs}s ago`;
  if (abs < 3600) return `${Math.round(abs / 60)}m${s < 0 ? " ago" : ""}`;
  return `${Math.round(abs / 3600)}h${s < 0 ? " ago" : ""}`;
}

/** T- countdown to a cutoff; negative → overdue "T+…". */
export function countdown(iso: string | null | undefined): { label: string; overdue: boolean; minutes: number } {
  if (!iso) return { label: "—", overdue: false, minutes: 0 };
  const minutes = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  const sign = minutes < 0 ? "+" : "-";
  const abs = Math.abs(minutes);
  return {
    label: abs < 60 ? `T${sign}${abs}m` : `T${sign}${Math.floor(abs / 60)}h${String(abs % 60).padStart(2, "0")}`,
    overdue: minutes < 0,
    minutes,
  };
}
