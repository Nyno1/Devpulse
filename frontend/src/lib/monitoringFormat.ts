import type { Monitor } from "./schemas";

export type StatusFilter = "all" | "up" | "down" | "paused";
export type UptimeTone = "up" | "warn" | "down" | "none";

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return `${value.toFixed(2)}%`;
}

export function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return `${Math.round(value)} ms`;
}

export function formatInterval(seconds: number): string {
  if (seconds % 3600 === 0) {
    return `Setiap ${seconds / 3600} jam`;
  }
  if (seconds % 60 === 0) {
    return `Setiap ${seconds / 60} menit`;
  }
  return `Setiap ${seconds} detik`;
}

export function uptimeTone(value: number | null | undefined): UptimeTone {
  if (value === null || value === undefined) {
    return "none";
  }
  if (value >= 99.9) {
    return "up";
  }
  if (value >= 95) {
    return "warn";
  }
  return "down";
}

/** Titik-titik polyline dalam viewBox 400x110. */
export function buildSparkline(
  values: readonly number[],
  width = 400,
  height = 110,
  padding = 10,
): string {
  if (values.length === 0) {
    return "";
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;
  const usable = height - padding * 2;
  const step = values.length > 1 ? width / (values.length - 1) : 0;

  return values
    .map((value, index) => {
      const x = values.length === 1 ? width / 2 : index * step;
      const y = span === 0 ? height / 2 : height - padding - ((value - min) / span) * usable;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

function matchesStatus(monitor: Monitor, status: StatusFilter): boolean {
  if (status === "all") {
    return true;
  }
  if (status === "paused") {
    return monitor.status === "paused";
  }
  if (monitor.status !== "active") {
    return false;
  }
  return monitor.health_state === status;
}

export function filterMonitors(
  monitors: readonly Monitor[],
  search: string,
  status: StatusFilter,
): Monitor[] {
  const query = search.trim().toLowerCase();
  return monitors.filter((monitor) => {
    const matchesSearch =
      query.length === 0 ||
      monitor.name.toLowerCase().includes(query) ||
      monitor.url.toLowerCase().includes(query);
    return matchesSearch && matchesStatus(monitor, status);
  });
}
