import type { MonitorAnalytics, MonitorTimeseries } from "./schemas";

export interface AnalyticsSummary {
  uptimePercentage: number | null;
  totalChecks: number;
  successfulChecks: number;
  incidentCount: number;
  downtimeSeconds: number;
  avgResponseMs: number | null;
}

export interface TrendPoint {
  bucketStart: string;
  uptimePercentage: number | null;
  avgResponseMs: number | null;
}

/** Gabungan beberapa monitor. Rata-rata respons dibobot dengan jumlah check yang sukses. */
export function aggregateAnalytics(items: readonly MonitorAnalytics[]): AnalyticsSummary {
  let totalChecks = 0;
  let successfulChecks = 0;
  let incidentCount = 0;
  let downtimeSeconds = 0;
  let weightedSum = 0;
  let weightedCount = 0;

  for (const item of items) {
    totalChecks += item.total_checks;
    successfulChecks += item.successful_checks;
    incidentCount += item.incident_count;
    downtimeSeconds += item.downtime_seconds;

    const avg = item.response_time.avg_ms;
    if (avg !== null && item.successful_checks > 0) {
      weightedSum += avg * item.successful_checks;
      weightedCount += item.successful_checks;
    }
  }

  return {
    uptimePercentage: totalChecks === 0 ? null : (successfulChecks / totalChecks) * 100,
    totalChecks,
    successfulChecks,
    incidentCount,
    downtimeSeconds,
    avgResponseMs: weightedCount === 0 ? null : weightedSum / weightedCount,
  };
}

/** Menggabungkan deret waktu beberapa monitor per bucket waktu yang sama. */
export function mergeTimeseries(series: readonly MonitorTimeseries[]): TrendPoint[] {
  const buckets = new Map<string, { total: number; ok: number; rtSum: number; rtWeight: number }>();

  for (const item of series) {
    for (const point of item.points) {
      const bucket = buckets.get(point.bucket_start) ?? { total: 0, ok: 0, rtSum: 0, rtWeight: 0 };
      bucket.total += point.total_checks;
      bucket.ok += point.successful_checks;
      if (point.avg_response_time_ms !== null && point.successful_checks > 0) {
        bucket.rtSum += point.avg_response_time_ms * point.successful_checks;
        bucket.rtWeight += point.successful_checks;
      }
      buckets.set(point.bucket_start, bucket);
    }
  }

  return [...buckets.entries()]
    .sort(([a], [b]) => Date.parse(a) - Date.parse(b))
    .map(([bucketStart, bucket]) => ({
      bucketStart,
      uptimePercentage: bucket.total === 0 ? null : (bucket.ok / bucket.total) * 100,
      avgResponseMs: bucket.rtWeight === 0 ? null : bucket.rtSum / bucket.rtWeight,
    }));
}

export function formatDuration(seconds: number): string {
  if (seconds < 60) {
    return `${seconds} detik`;
  }
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return `${minutes} menit`;
  }
  const hours = Math.floor(minutes / 60);
  const restMinutes = minutes % 60;
  return restMinutes === 0 ? `${hours} jam` : `${hours} jam ${restMinutes} menit`;
}
