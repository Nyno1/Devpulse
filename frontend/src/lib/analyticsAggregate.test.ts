import { describe, expect, it } from "vitest";
import {
  aggregateAnalytics,
  formatDuration,
  mergeTimeseries,
} from "./analyticsAggregate";
import type { MonitorAnalytics, MonitorTimeseries } from "./schemas";

function analytics(overrides: Partial<MonitorAnalytics>): MonitorAnalytics {
  return {
    monitor_id: 1,
    period: "7d",
    window_start: "2026-01-01T00:00:00Z",
    window_end: "2026-01-08T00:00:00Z",
    total_checks: 0,
    successful_checks: 0,
    failed_checks: 0,
    uptime_percentage: null,
    response_time: {
      avg_ms: null,
      min_ms: null,
      max_ms: null,
      p50_ms: null,
      p95_ms: null,
      p99_ms: null,
    },
    incident_count: 0,
    downtime_seconds: 0,
    ...overrides,
  };
}

describe("aggregateAnalytics", () => {
  it("menghitung uptime dari total check gabungan", () => {
    const summary = aggregateAnalytics([
      analytics({ total_checks: 100, successful_checks: 90 }),
      analytics({ total_checks: 100, successful_checks: 100 }),
    ]);
    expect(summary.uptimePercentage).toBe(95);
    expect(summary.totalChecks).toBe(200);
  });

  it("mengembalikan null kalau belum ada check", () => {
    expect(aggregateAnalytics([]).uptimePercentage).toBeNull();
    expect(aggregateAnalytics([]).avgResponseMs).toBeNull();
  });

  it("rata-rata respons dibobot dengan check yang sukses", () => {
    const summary = aggregateAnalytics([
      analytics({
        successful_checks: 10,
        response_time: { ...analytics({}).response_time, avg_ms: 100 },
      }),
      analytics({
        successful_checks: 30,
        response_time: { ...analytics({}).response_time, avg_ms: 200 },
      }),
    ]);
    expect(summary.avgResponseMs).toBe(175);
  });
});

describe("mergeTimeseries", () => {
  it("menggabungkan bucket yang sama dari monitor berbeda dan mengurutkannya", () => {
    const series: MonitorTimeseries[] = [
      {
        monitor_id: 1,
        period: "24h",
        bucket_seconds: 3600,
        points: [
          {
            bucket_start: "2026-01-01T01:00:00Z",
            total_checks: 10,
            successful_checks: 10,
            uptime_percentage: 100,
            avg_response_time_ms: 50,
          },
        ],
      },
      {
        monitor_id: 2,
        period: "24h",
        bucket_seconds: 3600,
        points: [
          {
            bucket_start: "2026-01-01T00:00:00Z",
            total_checks: 10,
            successful_checks: 5,
            uptime_percentage: 50,
            avg_response_time_ms: null,
          },
          {
            bucket_start: "2026-01-01T01:00:00Z",
            total_checks: 10,
            successful_checks: 5,
            uptime_percentage: 50,
            avg_response_time_ms: 150,
          },
        ],
      },
    ];

    const merged = mergeTimeseries(series);
    expect(merged.map((point) => point.bucketStart)).toEqual([
      "2026-01-01T00:00:00Z",
      "2026-01-01T01:00:00Z",
    ]);
    expect(merged[1]?.uptimePercentage).toBe(75);
    // Rata-rata respons dibobot jumlah check sukses: (50 * 10 + 150 * 5) / 15.
    expect(merged[1]?.avgResponseMs).toBeCloseTo(83.33, 2);
  });
});

describe("formatDuration", () => {
  it("menampilkan satuan yang sesuai", () => {
    expect(formatDuration(45)).toBe("45 detik");
    expect(formatDuration(600)).toBe("10 menit");
    expect(formatDuration(3600)).toBe("1 jam");
    expect(formatDuration(3900)).toBe("1 jam 5 menit");
  });
});
