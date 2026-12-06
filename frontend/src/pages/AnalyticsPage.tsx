import { useMemo, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Icon } from "../components/Icon";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import { aggregateAnalytics, formatDuration, mergeTimeseries } from "../lib/analyticsAggregate";
import { getMonitorAnalytics, getMonitorTimeseries, listMonitors } from "../lib/endpoints";
import { formatMs, formatPercent, uptimeTone } from "../lib/monitoringFormat";
import type { AnalyticsPeriod } from "../lib/schemas";
import "./AnalyticsPage.css";

const PERIODS: { value: AnalyticsPeriod; label: string }[] = [
  { value: "24h", label: "24 jam" },
  { value: "7d", label: "7 hari" },
  { value: "30d", label: "30 hari" },
];

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Gagal memuat data";
}

export function AnalyticsPage() {
  const [period, setPeriod] = useState<AnalyticsPeriod>("7d");

  const monitorsQuery = useQuery({
    queryKey: ["monitors", "list"],
    queryFn: ({ signal }) => listMonitors({ limit: 100 }, { signal }),
  });

  const monitors = useMemo(() => monitorsQuery.data?.items ?? [], [monitorsQuery.data]);

  const analyticsQueries = useQueries({
    queries: monitors.map((monitor) => ({
      queryKey: ["monitors", monitor.id, "analytics", period],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        getMonitorAnalytics(monitor.id, period, { signal }),
    })),
  });

  const seriesQueries = useQueries({
    queries: monitors.map((monitor) => ({
      queryKey: ["monitors", monitor.id, "timeseries", period],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        getMonitorTimeseries(monitor.id, period, { signal }),
    })),
  });

  if (monitorsQuery.isPending) {
    return (
      <div className="analytics">
        <PageHeader title="Analytics" subtitle="Ringkasan uptime semua monitor kamu." />
        <p role="status" className="analytics-state">
          Memuat analytics...
        </p>
      </div>
    );
  }

  if (monitorsQuery.isError) {
    return (
      <div className="analytics">
        <PageHeader title="Analytics" subtitle="Ringkasan uptime semua monitor kamu." />
        <p role="alert" className="analytics-state analytics-state--error">
          {errorMessage(monitorsQuery.error)}
        </p>
      </div>
    );
  }

  const loaded = analyticsQueries.flatMap((query) => (query.data ? [query.data] : []));
  const loadedSeries = seriesQueries.flatMap((query) => (query.data ? [query.data] : []));
  const summary = aggregateAnalytics(loaded);
  const trend = mergeTimeseries(loadedSeries);
  const isLoading =
    analyticsQueries.some((query) => query.isPending) ||
    seriesQueries.some((query) => query.isPending);

  return (
    <div className="analytics">
      <PageHeader
        title="Analytics"
        subtitle="Ringkasan uptime semua monitor kamu."
        actions={
          <div className="period-switch" role="group" aria-label="Rentang waktu">
            {PERIODS.map((item) => (
              <button
                key={item.value}
                type="button"
                className={`period-switch__btn${period === item.value ? " is-active" : ""}`}
                aria-pressed={period === item.value}
                onClick={() => setPeriod(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
        }
      />

      {monitors.length === 0 ? (
        <div className="empty-state">
          <span className="empty-state__icon">
            <Icon name="analytics" size={18} />
          </span>
          <p>Belum ada monitor. Tambahkan monitor dulu untuk melihat analytics.</p>
          <Link to="/monitoring" className="btn btn--primary btn--sm">
            Tambah monitor
            <Icon name="plus" size={14} />
          </Link>
        </div>
      ) : (
        <>
          <div className="metric-grid">
            <MetricCard
              label="Uptime gabungan"
              value={formatPercent(summary.uptimePercentage)}
              hint="Dari seluruh monitor"
              inverted
              loading={isLoading}
            />
            <MetricCard
              label="Total check"
              value={summary.totalChecks.toLocaleString("id-ID")}
              hint="Pengecekan pada periode ini"
              loading={isLoading}
            />
            <MetricCard
              label="Insiden"
              value={summary.incidentCount}
              hint="Insiden tercatat"
              loading={isLoading}
            />
            <MetricCard
              label="Total downtime"
              value={formatDuration(summary.downtimeSeconds)}
              hint="Akumulasi waktu down"
              loading={isLoading}
            />
            <MetricCard
              label="Rata-rata respons"
              value={formatMs(summary.avgResponseMs)}
              hint="Dibobot jumlah check sukses"
              loading={isLoading}
            />
          </div>

          <section className="monitor-card analytics-card" aria-labelledby="trend-title">
            <div className="analytics-card__head">
              <div>
                <h2 id="trend-title" className="analytics-card__title">
                  Tren uptime
                </h2>
                <p className="analytics-card__hint">Persentase uptime gabungan per bucket waktu.</p>
              </div>
              <div className="trend-legend" aria-hidden="true">
                <span>
                  <i className="legend-dot" /> ≥ 99.9%
                </span>
                <span>
                  <i className="legend-dot legend-dot--warn" /> 95–99.9%
                </span>
                <span>
                  <i className="legend-dot legend-dot--down" /> &lt; 95%
                </span>
              </div>
            </div>
            {trend.length === 0 ? (
              <p className="analytics-state">Belum ada data untuk periode ini.</p>
            ) : (
              <div className="trend-bars" role="img" aria-label={`${trend.length} titik data uptime`}>
                {trend.map((point) => (
                  <span
                    key={point.bucketStart}
                    className={`trend-bar trend-bar--${uptimeTone(point.uptimePercentage)}`}
                    style={{ height: `${Math.max(point.uptimePercentage ?? 0, 4)}%` }}
                    title={`${new Date(point.bucketStart).toLocaleString("id-ID")}: ${formatPercent(point.uptimePercentage)}`}
                  />
                ))}
              </div>
            )}
          </section>

          <section className="monitor-card analytics-card" aria-labelledby="per-monitor-title">
            <h2 id="per-monitor-title" className="analytics-card__title analytics-card__title--spaced">
              Per monitor
            </h2>
            <div className="table-wrap">
              <table className="analytics-table">
                <thead>
                  <tr>
                    <th scope="col">Monitor</th>
                    <th scope="col" className="num">
                      Uptime
                    </th>
                    <th scope="col" className="num">
                      Rata-rata respons
                    </th>
                    <th scope="col" className="num">
                      Insiden
                    </th>
                    <th scope="col" className="num">
                      Downtime
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {monitors.map((monitor, index) => {
                    const query = analyticsQueries[index];
                    const data = query?.data;
                    if (query?.isError) {
                      return (
                        <tr key={monitor.id}>
                          <td>{monitor.name}</td>
                          <td colSpan={4} className="analytics-state--error">
                            {errorMessage(query.error)}
                          </td>
                        </tr>
                      );
                    }
                    return (
                      <tr key={monitor.id}>
                        <td>{monitor.name}</td>
                        <td className="num" data-label="Uptime">
                          {formatPercent(data?.uptime_percentage)}
                        </td>
                        <td className="num" data-label="Rata-rata respons">
                          {formatMs(data?.response_time.avg_ms)}
                        </td>
                        <td className="num" data-label="Insiden">
                          {data?.incident_count ?? "—"}
                        </td>
                        <td className="num" data-label="Downtime">
                          {data ? formatDuration(data.downtime_seconds) : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
