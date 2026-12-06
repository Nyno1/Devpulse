import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../lib/api";
import { ConfirmDialog, MonitorFormDialog } from "../components/MonitorDialogs";
import { Icon } from "../components/Icon";
import { PageHeader } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import {
  createMonitor,
  deleteMonitor,
  setMonitorEnabled,
  updateMonitor,
} from "../lib/monitorActions";
import { valuesFromMonitor, type MonitorPayload } from "../lib/monitorForm";
import {
  getMonitorAnalytics,
  getMonitorTimeseries,
  listIncidents,
  listMonitors,
} from "../lib/endpoints";
import { timeAgo } from "../lib/format";
import {
  buildSparkline,
  filterMonitors,
  formatInterval,
  formatMs,
  formatPercent,
  uptimeTone,
  type StatusFilter,
} from "../lib/monitoringFormat";
import type { Incident, Monitor, TimeseriesPoint } from "../lib/schemas";
import "./MonitoringPage.css";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Gagal memuat data";
}

type FormState = { kind: "create" } | { kind: "edit"; monitor: Monitor };

const STATUS_FILTERS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "Semua" },
  { value: "up", label: "Up" },
  { value: "down", label: "Down" },
  { value: "paused", label: "Paused" },
];

export function MonitoringPage() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [selectedId, setSelectedId] = useState<Monitor["id"] | null>(null);
  const [formState, setFormState] = useState<FormState | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Monitor | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const monitorsQuery = useQuery({
    queryKey: ["monitors", "list"],
    queryFn: ({ signal }) => listMonitors({ limit: 100 }, { signal }),
  });

  const items = monitorsQuery.data?.items;
  const visible = useMemo(
    () => filterMonitors(items ?? [], search, statusFilter),
    [items, search, statusFilter],
  );
  const selected = visible.find((m) => m.id === selectedId) ?? visible[0] ?? null;

  function refreshData() {
    return Promise.all([
      queryClient.invalidateQueries({ queryKey: ["monitors"] }),
      queryClient.invalidateQueries({ queryKey: ["incidents"] }),
    ]);
  }

  function closeForm() {
    setFormState(null);
    saveMutation.reset();
  }

  function closeDelete() {
    setPendingDelete(null);
    deleteMutation.reset();
  }

  const saveMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number | null; payload: MonitorPayload }) =>
      id === null ? createMonitor(payload) : updateMonitor(id, payload),
    onSuccess: () => {
      setFormState(null);
      setActionError(null);
      void refreshData();
    },
  });

  const toggleMutation = useMutation({
    mutationFn: (monitor: Monitor) => setMonitorEnabled(monitor.id, monitor.status === "paused"),
    onSuccess: () => {
      setActionError(null);
      void refreshData();
    },
    onError: (error) => setActionError(errorMessage(error)),
  });

  const deleteMutation = useMutation({
    mutationFn: (monitor: Monitor) => deleteMonitor(monitor.id),
    onSuccess: () => {
      setPendingDelete(null);
      setSelectedId(null);
      setActionError(null);
      void refreshData();
    },
    onError: (error) => {
      // 404 berarti monitor sudah dihapus di server: tutup dialog dan muat ulang daftar.
      if (error instanceof ApiError && error.status === 404) {
        setPendingDelete(null);
        setSelectedId(null);
        deleteMutation.reset();
        void refreshData();
      }
    },
  });

  function openCreateDialog() {
    setFormState({ kind: "create" });
  }

  return (
    <div className="monitoring">
      <PageHeader
        title="Website Monitoring"
        subtitle="Pantau ketersediaan dan waktu respons endpoint kamu."
        actions={
          <button type="button" className="btn btn--primary" onClick={openCreateDialog}>
            <Icon name="plus" size={16} />
            Tambah monitor
          </button>
        }
      />

      <div className="monitoring__toolbar">
        <label className="search-box">
          <Icon name="search" size={16} />
          <input
            type="search"
            placeholder="Cari monitor..."
            aria-label="Cari monitor"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <div className="filter-tabs" role="group" aria-label="Filter status">
          {STATUS_FILTERS.map((item) => (
            <button
              key={item.value}
              type="button"
              className={`filter-tabs__btn${statusFilter === item.value ? " is-active" : ""}`}
              aria-pressed={statusFilter === item.value}
              onClick={() => setStatusFilter(item.value)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {actionError && (
        <p role="alert" className="monitoring__state monitoring__state--error">
          {actionError}
        </p>
      )}

      {monitorsQuery.isPending && (
        <p role="status" className="monitoring__state">
          Memuat monitor...
        </p>
      )}

      {monitorsQuery.isError && (
        <p role="alert" className="monitoring__state monitoring__state--error">
          {errorMessage(monitorsQuery.error)}
        </p>
      )}

      {monitorsQuery.isSuccess && (
        <div className="monitoring__layout">
          <section className="monitor-card monitoring__table-card" aria-label="Daftar monitor">
            {visible.length === 0 ? (
              <div className="empty-state">
                <span className="empty-state__icon">
                  <Icon name={(items ?? []).length === 0 ? "monitoring" : "search"} size={18} />
                </span>
                <p>
                  {(items ?? []).length === 0
                    ? "Belum ada monitor. Tambahkan endpoint pertama untuk mulai memantau."
                    : "Tidak ada monitor yang cocok dengan pencarian atau filter."}
                </p>
                {(items ?? []).length === 0 ? (
                  <button type="button" className="btn btn--primary btn--sm" onClick={openCreateDialog}>
                    <Icon name="plus" size={14} />
                    Tambah monitor
                  </button>
                ) : null}
              </div>
            ) : (
              <div className="table-scroll">
                <table className="monitor-table">
                  <thead>
                    <tr>
                      <th scope="col">Monitor</th>
                      <th scope="col">Status</th>
                      <th scope="col">Interval</th>
                      <th scope="col">Terakhir dicek</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((monitor) => {
                      const isSelected = selected?.id === monitor.id;
                      return (
                        <tr key={monitor.id} className={isSelected ? "is-selected" : undefined}>
                          <td>
                            <button
                              type="button"
                              className="monitor-row"
                              aria-pressed={isSelected}
                              onClick={() => setSelectedId(monitor.id)}
                            >
                              <span className="monitor-row__name">{monitor.name}</span>
                              <span className="monitor-row__url">{monitor.url}</span>
                            </button>
                          </td>
                          <td data-label="Status">
                            {monitor.status === "paused" ? (
                              <span className="pill pill--paused">Paused</span>
                            ) : (
                              <StatusPill state={monitor.health_state} />
                            )}
                          </td>
                          <td data-label="Interval">{formatInterval(monitor.check_interval_seconds)}</td>
                          <td data-label="Terakhir dicek">
                            {monitor.last_checked_at ? timeAgo(monitor.last_checked_at) : "Belum pernah"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {selected && (
            <MonitorDetail
              monitor={selected}
              togglePending={toggleMutation.isPending && toggleMutation.variables?.id === selected.id}
              onEdit={() => setFormState({ kind: "edit", monitor: selected })}
              onToggle={() => toggleMutation.mutate(selected)}
              onDelete={() => setPendingDelete(selected)}
            />
          )}
        </div>
      )}

      {formState?.kind === "create" && (
        <MonitorFormDialog
          mode="create"
          pending={saveMutation.isPending}
          serverError={saveMutation.isError ? errorMessage(saveMutation.error) : null}
          onCancel={closeForm}
          onSubmit={(payload) => saveMutation.mutate({ id: null, payload })}
        />
      )}

      {formState?.kind === "edit" && (
        <MonitorFormDialog
          mode="edit"
          initial={valuesFromMonitor(formState.monitor)}
          pending={saveMutation.isPending}
          serverError={saveMutation.isError ? errorMessage(saveMutation.error) : null}
          onCancel={closeForm}
          onSubmit={(payload) => saveMutation.mutate({ id: formState.monitor.id, payload })}
        />
      )}

      {pendingDelete && (
        <ConfirmDialog
          title="Hapus monitor?"
          message={`Monitor "${pendingDelete.name}" beserta riwayat pengecekan dan insidennya akan dihapus permanen.`}
          confirmLabel="Hapus"
          pending={deleteMutation.isPending}
          error={deleteMutation.isError ? errorMessage(deleteMutation.error) : null}
          onCancel={closeDelete}
          onConfirm={() => deleteMutation.mutate(pendingDelete)}
        />
      )}
    </div>
  );
}

interface MonitorDetailProps {
  monitor: Monitor;
  togglePending: boolean;
  onEdit: () => void;
  onToggle: () => void;
  onDelete: () => void;
}

function MonitorDetail({ monitor, togglePending, onEdit, onToggle, onDelete }: MonitorDetailProps) {
  const analytics = useQuery({
    queryKey: ["monitors", monitor.id, "analytics", "30d"],
    queryFn: ({ signal }) => getMonitorAnalytics(monitor.id, "30d", { signal }),
  });

  const series = useQuery({
    queryKey: ["monitors", monitor.id, "timeseries", "30d"],
    queryFn: ({ signal }) => getMonitorTimeseries(monitor.id, "30d", { signal }),
  });

  const incidents = useQuery({
    queryKey: ["incidents", "monitor", monitor.id],
    queryFn: ({ signal }) => listIncidents({ monitor_id: monitor.id, limit: 5 }, { signal }),
    select: (page): Incident[] => page.items,
  });

  const points = series.data?.points ?? [];
  const isPaused = monitor.status === "paused";

  return (
    <section className="monitor-card monitor-detail" aria-labelledby="monitor-detail-title">
      <header className="monitor-detail__header">
        <div className="monitor-detail__identity">
          <h2 id="monitor-detail-title">{monitor.name}</h2>
          <a href={monitor.url} target="_blank" rel="noreferrer">
            <span>{monitor.url}</span>
            <Icon name="external" size={12} />
          </a>
        </div>
        {isPaused ? (
          <span className="pill pill--paused">Paused</span>
        ) : (
          <StatusPill state={monitor.health_state} />
        )}
      </header>

      <p className="monitor-detail__meta">
        {monitor.last_checked_at
          ? `Terakhir dicek ${timeAgo(monitor.last_checked_at)}`
          : "Belum pernah dicek"}
      </p>

      <dl className="monitor-detail__kpis">
        <div className="kpi">
          <dt>Uptime, 30 hari</dt>
          <dd>{formatPercent(analytics.data?.uptime_percentage)}</dd>
        </div>
        <div className="kpi">
          <dt>Rata-rata respons</dt>
          <dd>{formatMs(analytics.data?.response_time.avg_ms)}</dd>
        </div>
        <div className="kpi">
          <dt>Status diharapkan</dt>
          <dd>{monitor.expected_status_code}</dd>
        </div>
        <div className="kpi">
          <dt>Metode</dt>
          <dd>{monitor.http_method}</dd>
        </div>
      </dl>

      <div>
        <div className="monitor-detail__caption">
          <span>Uptime per hari, 30 hari terakhir</span>
        </div>
        <UptimeBars points={points} />
      </div>

      <div>
        <div className="monitor-detail__caption">
          <span>Waktu respons rata-rata (ms)</span>
        </div>
        <ResponseChart points={points} />
      </div>

      <div>
        <div className="monitor-detail__caption">
          <span>Insiden terbaru</span>
        </div>
        {incidents.data && incidents.data.length > 0 ? (
          <ul className="incident-list">
            {incidents.data.map((incident) => (
              <li key={incident.id}>
                <span>{incident.cause ?? "Penyebab tidak diketahui"}</span>
                <span>{timeAgo(incident.started_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="monitor-detail__empty">Tidak ada insiden</p>
        )}
      </div>

      <div className="monitor-detail__actions">
        <button type="button" className="btn btn--secondary" onClick={onToggle} disabled={togglePending}>
          {togglePending ? "Memproses..." : isPaused ? "Resume" : "Pause"}
        </button>
        <button type="button" className="btn btn--secondary" onClick={onEdit}>
          Edit
        </button>
        <button type="button" className="btn btn--danger" onClick={onDelete}>
          Hapus
        </button>
      </div>
    </section>
  );
}

function UptimeBars({ points }: { points: readonly TimeseriesPoint[] }) {
  const recent = points.slice(-30);
  if (recent.length === 0) {
    return <p className="monitor-detail__empty">Belum ada data</p>;
  }

  return (
    <div className="uptime-bars" role="img" aria-label={`${recent.length} bar uptime harian`}>
      {recent.map((point) => (
        <span
          key={point.bucket_start}
          className={`uptime-bar uptime-bar--${uptimeTone(point.uptime_percentage)}`}
          title={`${point.bucket_start.slice(0, 10)}: ${formatPercent(point.uptime_percentage)}`}
        />
      ))}
    </div>
  );
}

function ResponseChart({ points }: { points: readonly TimeseriesPoint[] }) {
  const values = points.flatMap((point) =>
    point.avg_response_time_ms === null ? [] : [point.avg_response_time_ms],
  );

  if (values.length < 2) {
    return <p className="monitor-detail__empty">Belum cukup data untuk grafik</p>;
  }

  return (
    <svg
      viewBox="0 0 400 110"
      width="100%"
      role="img"
      aria-label={`Grafik waktu respons dari ${values.length} titik data`}
      className="response-chart"
    >
      <g className="response-chart__grid">
        <line x1="0" y1="20" x2="400" y2="20" />
        <line x1="0" y1="60" x2="400" y2="60" />
        <line x1="0" y1="100" x2="400" y2="100" />
      </g>
      <polyline
        fill="none"
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={buildSparkline(values)}
      />
    </svg>
  );
}
