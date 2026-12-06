import { apiRequest } from "./api";
import {
  incidentPageSchema,
  monitorAnalyticsSchema,
  monitorPageSchema,
  monitorTimeseriesSchema,
  type AnalyticsPeriod,
} from "./schemas";

interface RequestOpts {
  signal?: AbortSignal;
}

type QueryParams = Record<string, string | number | undefined>;

function withQuery(path: string, params: QueryParams): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return query.length > 0 ? `${path}?${query}` : path;
}

export type ListMonitorsQuery = { limit?: number; offset?: number; status?: "active" | "paused" };
export type ListIncidentsQuery = {
  monitor_id?: number;
  status?: "open" | "resolved";
  limit?: number;
  offset?: number;
};

export function listMonitors(query: ListMonitorsQuery = {}, opts: RequestOpts = {}) {
  return apiRequest(withQuery("/monitors", query), monitorPageSchema, { signal: opts.signal });
}

export function getMonitorAnalytics(
  monitorId: number,
  period: AnalyticsPeriod,
  opts: RequestOpts = {},
) {
  return apiRequest(
    withQuery(`/monitors/${monitorId}/analytics`, { period }),
    monitorAnalyticsSchema,
    { signal: opts.signal },
  );
}

export function getMonitorTimeseries(
  monitorId: number,
  period: AnalyticsPeriod,
  opts: RequestOpts = {},
) {
  return apiRequest(
    withQuery(`/monitors/${monitorId}/analytics/timeseries`, { period }),
    monitorTimeseriesSchema,
    { signal: opts.signal },
  );
}

export function listIncidents(query: ListIncidentsQuery = {}, opts: RequestOpts = {}) {
  return apiRequest(withQuery("/incidents", query), incidentPageSchema, { signal: opts.signal });
}
