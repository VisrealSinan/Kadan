/** Wording the sidebar builds from schedule and time values. */

/** "Today around 9:00 AM" / "In about 12 min" for a routine whose time is not exact. */
export function aroundLabel(next: string): string {
  if (!next || next === "Any moment" || next === "Due soon") return next;
  if (next.startsWith("In ")) return `In about ${next.slice(3)}`;
  const dated = next.lastIndexOf(" · ");
  if (dated >= 0) return `${next.slice(0, dated)} · around ${next.slice(dated + 3)}`;
  const day = next.match(/^(Today|Tomorrow) (.+)$/);
  if (day) return `${day[1]} around ${day[2]}`;
  return `Around ${next}`;
}

const UNITS: Record<string, string> = { m: "minute", h: "hour", d: "day" };

/** Status of a task in Later: "Back in 2 hours", or "Back soon" once the time is nearly up. */
export function backInLabel(left: string | null): string {
  const parts = left?.match(/^(\d+)([mhd])$/);
  if (!parts) return left ? `Back in ${left}` : "Back soon";
  const count = Number(parts[1]);
  return `Back in ${count} ${UNITS[parts[2]]}${count === 1 ? "" : "s"}`;
}

/** "1 routine run failed" / "3 routine runs failed". */
export function failedRunsLabel(count: number): string {
  return `${count} routine ${count === 1 ? "run" : "runs"} failed`;
}
