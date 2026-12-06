import { z } from "zod";

export const monitorStatusSchema = z.enum(["active", "paused"]);
export const healthStateSchema = z.enum(["unknown", "up", "down"]);

export const monitorSchema = z.object({
  id: z.number().int(),
  name: z.string(),
  url: z.string(),
  // Daftar enum HTTP method belum dikonfirmasi, jadi dibiarkan string.
  http_method: z.string(),
  headers: z.record(z.string(), z.string()).nullable(),
  check_interval_seconds: z.number().int(),
  timeout_seconds: z.number().int(),
  expected_status_code: z.number().int(),
  status: monitorStatusSchema,
  health_state: healthStateSchema,
  last_checked_at: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
});

export const monitorPageSchema = z.object({
  items: z.array(monitorSchema),
  total: z.number().int(),
  limit: z.number().int(),
  offset: z.number().int(),
});

export const incidentSchema = z.object({
  id: z.number().int(),
  monitor_id: z.number().int(),
  started_at: z.string(),
  resolved_at: z.string().nullable(),
  duration_seconds: z.number().int().nullable(),
  cause: z.string().nullable(),
  is_open: z.boolean(),
});

export const incidentPageSchema = z.object({
  items: z.array(incidentSchema),
  total: z.number().int(),
  limit: z.number().int(),
  offset: z.number().int(),
});

export const responseTimeSchema = z.object({
  avg_ms: z.number().nullable(),
  min_ms: z.number().nullable(),
  max_ms: z.number().nullable(),
  p50_ms: z.number().nullable(),
  p95_ms: z.number().nullable(),
  p99_ms: z.number().nullable(),
});

export const monitorAnalyticsSchema = z.object({
  monitor_id: z.number().int(),
  period: z.enum(["24h", "7d", "30d"]),
  window_start: z.string(),
  window_end: z.string(),
  total_checks: z.number().int(),
  successful_checks: z.number().int(),
  failed_checks: z.number().int(),
  uptime_percentage: z.number().nullable(),
  response_time: responseTimeSchema,
  incident_count: z.number().int(),
  downtime_seconds: z.number().int(),
});

export const timeseriesPointSchema = z.object({
  bucket_start: z.string(),
  total_checks: z.number().int(),
  successful_checks: z.number().int(),
  uptime_percentage: z.number().nullable(),
  avg_response_time_ms: z.number().nullable(),
});

export const monitorTimeseriesSchema = z.object({
  monitor_id: z.number().int(),
  period: z.enum(["24h", "7d", "30d"]),
  bucket_seconds: z.number().int(),
  points: z.array(timeseriesPointSchema),
});

export const loginResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.string(),
  expires_in: z.number(),
});

export type MonitorStatus = z.infer<typeof monitorStatusSchema>;
export type HealthState = z.infer<typeof healthStateSchema>;
export type Monitor = z.infer<typeof monitorSchema>;
export type Incident = z.infer<typeof incidentSchema>;
export type MonitorAnalytics = z.infer<typeof monitorAnalyticsSchema>;
export type TimeseriesPoint = z.infer<typeof timeseriesPointSchema>;
export type MonitorTimeseries = z.infer<typeof monitorTimeseriesSchema>;
export type AnalyticsPeriod = MonitorAnalytics["period"];
