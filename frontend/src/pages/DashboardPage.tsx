import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Icon } from "../components/Icon";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import { listIncidents, listMonitors } from "../lib/endpoints";
import { timeAgo } from "../lib/format";
import { formatInterval } from "../lib/monitoringFormat";
import "./DashboardPage.css";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Gagal memuat data";
}

export function DashboardPage() {
  const monitorsQuery = useQuery({
    queryKey: ["monitors", "list"],
    queryFn: ({ signal }) => listMonitors({ limit: 100 }, { signal }),
  });

  const incidentsQuery = useQuery({
    queryKey: ["incidents", "open"],
    queryFn: ({ signal }) => listIncidents({ status: "open", limit: 5 }, { signal }),
  });

  const header = (
    <PageHeader
      title="Dashboard"
      subtitle="Ringkasan status seluruh layanan yang kamu pantau."
      actions={
        <Link to="/monitoring" className="btn btn--secondary">
          Kelola monitor
          <Icon name="arrowRight" size={15} />
        </Link>
      }
    />
  );

  if (monitorsQuery.isPending) {
    return (
      <div className="dashboard">
        {header}
        <p role="status" className="dashboard__state">
          Memuat dashboard...
        </p>
      </div>
    );
  }

  if (monitorsQuery.isError) {
    return (
      <div className="dashboard">
        {header}
        <p role="alert" className="dashboard__state dashboard__state--error">
          {errorMessage(monitorsQuery.error)}
        </p>
      </div>
    );
  }

  const monitors = monitorsQuery.data.items;
  const active = monitors.filter((monitor) => monitor.status === "active");
  const upCount = active.filter((monitor) => monitor.health_state === "up").length;
  const downCount = active.filter((monitor) => monitor.health_state === "down").length;
  const openIncidents = incidentsQuery.data?.total ?? 0;
  const monitorNames = new Map(monitors.map((monitor) => [monitor.id, monitor.name]));

  return (
    <div className="dashboard">
      {header}

      <div className="metric-grid">
        <MetricCard
          label="Total monitor"
          value={monitorsQuery.data.total}
          hint="Terdaftar di akun kamu"
          inverted
        />
        <MetricCard label="Up" value={upCount} hint="Aktif dan sehat" />
        <MetricCard label="Down" value={downCount} hint="Butuh perhatian" />
        <MetricCard label="Insiden terbuka" value={openIncidents} hint="Belum ditangani" />
      </div>

      <div className="dashboard__panels">
        <section className="monitor-card panel" aria-labelledby="dash-monitors">
          <header className="panel__header">
            <div className="panel__heading">
              <h2 id="dash-monitors" className="panel__title">
                Monitor
              </h2>
              <span className="panel__count">{monitors.length}</span>
            </div>
            <Link to="/monitoring" className="panel__link">
              Lihat semua
              <Icon name="arrowRight" size={13} />
            </Link>
          </header>

          {monitors.length === 0 ? (
            <div className="empty-state empty-state--compact">
              <span className="empty-state__icon">
                <Icon name="monitoring" size={17} />
              </span>
              <p>Tambahkan monitor pertamamu untuk mulai memantau uptime layanan.</p>
              <Link to="/monitoring" className="btn btn--primary btn--sm">
                Tambah monitor
                <Icon name="plus" size={14} />
              </Link>
            </div>
          ) : (
            <ul className="dashboard-list">
              {monitors.slice(0, 5).map((monitor) => (
                <li key={monitor.id} className="dashboard-list__item">
                  <div className="dashboard-list__main">
                    <span className="dashboard-list__name">{monitor.name}</span>
                    <span className="dashboard-list__meta">{monitor.url}</span>
                  </div>
                  <div className="dashboard-list__end">
                    {monitor.status === "paused" ? (
                      <span className="pill pill--paused">Paused</span>
                    ) : (
                      <StatusPill state={monitor.health_state} />
                    )}
                    <span className="dashboard-list__meta">
                      {formatInterval(monitor.check_interval_seconds)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="monitor-card panel" aria-labelledby="dash-incidents">
          <header className="panel__header">
            <div className="panel__heading">
              <h2 id="dash-incidents" className="panel__title">
                Insiden terbuka
              </h2>
              {openIncidents > 0 ? <span className="panel__count">{openIncidents}</span> : null}
            </div>
          </header>

          {incidentsQuery.isPending && <p className="dashboard__state">Memuat insiden...</p>}

          {incidentsQuery.isError && (
            <p role="alert" className="dashboard__state dashboard__state--error">
              {errorMessage(incidentsQuery.error)}
            </p>
          )}

          {incidentsQuery.isSuccess && incidentsQuery.data.items.length === 0 && (
            <div className="empty-state empty-state--compact">
              <span className="empty-state__icon">
                <Icon name="check" size={17} />
              </span>
              <p>Tidak ada insiden terbuka saat ini.</p>
            </div>
          )}

          {incidentsQuery.isSuccess && incidentsQuery.data.items.length > 0 && (
            <ul className="dashboard-list">
              {incidentsQuery.data.items.map((incident) => (
                <li key={incident.id} className="dashboard-list__item dashboard-list__item--stack">
                  <span className="dashboard-list__name">
                    {monitorNames.get(incident.monitor_id) ?? `Monitor #${incident.monitor_id}`}
                  </span>
                  <span className="dashboard-list__meta">
                    {incident.cause ?? "Penyebab tidak diketahui"} · {timeAgo(incident.started_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
