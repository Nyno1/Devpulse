import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../components/PageHeader";
import {
  getNotificationPreferences,
  getStatusPageSettings,
  isValidSlug,
  normalizeSlug,
  toApiTime,
  toFormTime,
  updateMonitorVisibility,
  updateNotificationPreferences,
  updateStatusSlug,
  type AlertLevel,
  type NotificationPreference,
  type StatusPageSettings,
} from "../lib/settings";
import "./SettingsPage.css";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Terjadi kesalahan";
}

export function SettingsPage() {
  return (
    <div className="settings">
      <PageHeader
        title="Settings & Notifikasi"
        subtitle="Atur cara kamu menerima alert dan tampilan halaman status publik."
      />

      <div className="settings__grid">
        <NotificationSection />
        <StatusPageSection />
      </div>
    </div>
  );
}

function NotificationSection() {
  const query = useQuery({
    queryKey: ["notification-preferences"],
    queryFn: ({ signal }) => getNotificationPreferences(signal),
  });

  if (query.isPending) {
    return (
      <section className="monitor-card settings-card">
        <p className="settings__state">Memuat preferensi...</p>
      </section>
    );
  }
  if (query.isError) {
    return (
      <section className="monitor-card settings-card">
        <p role="alert" className="settings__state settings__state--error">
          {errorMessage(query.error)}
        </p>
      </section>
    );
  }
  return <NotificationPreferencesForm initial={query.data} />;
}

interface NotificationFormState {
  alert_level: AlertLevel;
  email_enabled: boolean;
  push_enabled: boolean;
  chat_enabled: boolean;
  pager_enabled: boolean;
  quiet_hours_enabled: boolean;
  quiet_start: string;
  quiet_end: string;
  timezone: string;
}

const ALERT_OPTIONS: { value: AlertLevel; label: string }[] = [
  { value: "all", label: "Semua event" },
  { value: "incidents", label: "Hanya insiden" },
  { value: "critical", label: "Hanya critical" },
];

function toFormState(pref: NotificationPreference): NotificationFormState {
  return {
    alert_level: pref.alert_level,
    email_enabled: pref.email_enabled,
    push_enabled: pref.push_enabled,
    chat_enabled: pref.chat_enabled,
    pager_enabled: pref.pager_enabled,
    quiet_hours_enabled: pref.quiet_hours_enabled,
    quiet_start: toFormTime(pref.quiet_start),
    quiet_end: toFormTime(pref.quiet_end),
    timezone: pref.timezone,
  };
}

function toPayload(values: NotificationFormState): NotificationPreference {
  return {
    alert_level: values.alert_level,
    email_enabled: values.email_enabled,
    push_enabled: values.push_enabled,
    chat_enabled: values.chat_enabled,
    pager_enabled: values.pager_enabled,
    quiet_hours_enabled: values.quiet_hours_enabled,
    quiet_start: toApiTime(values.quiet_start),
    quiet_end: toApiTime(values.quiet_end),
    timezone: values.timezone.trim(),
  };
}

function NotificationPreferencesForm({ initial }: { initial: NotificationPreference }) {
  const queryClient = useQueryClient();
  const [values, setValues] = useState<NotificationFormState>(() => toFormState(initial));
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const mutation = useMutation({
    mutationFn: (payload: NotificationPreference) => updateNotificationPreferences(payload),
    onSuccess: (data) => {
      queryClient.setQueryData(["notification-preferences"], data);
      setSaved(true);
    },
  });

  function patch(next: Partial<NotificationFormState>) {
    setSaved(false);
    setFormError(null);
    mutation.reset();
    setValues((prev) => ({ ...prev, ...next }));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const timezone = values.timezone.trim();
    if (timezone.length === 0 || timezone.length > 64) {
      setFormError("Zona waktu wajib diisi (maksimal 64 karakter)");
      return;
    }
    setFormError(null);
    mutation.mutate(toPayload(values));
  }

  const message = formError ?? (mutation.isError ? errorMessage(mutation.error) : null);

  return (
    <section className="monitor-card settings-card" aria-labelledby="notif-title">
      <h2 id="notif-title" className="settings-card__title">
        Notifikasi
      </h2>
      <p className="settings-card__hint">Atur kapan dan lewat apa kamu dikabari</p>

      <form className="settings-form" onSubmit={handleSubmit}>
        <fieldset className="settings-fieldset">
          <legend>Level alert</legend>
          {ALERT_OPTIONS.map((option) => (
            <label key={option.value} className="settings-option">
              <input
                type="radio"
                name="alert_level"
                value={option.value}
                checked={values.alert_level === option.value}
                onChange={() => patch({ alert_level: option.value })}
              />
              {option.label}
            </label>
          ))}
        </fieldset>

        <fieldset className="settings-fieldset">
          <legend>Channel</legend>
          <ToggleRow
            title="Email"
            hint="Kirim alert ke email akun kamu"
            checked={values.email_enabled}
            onChange={(checked) => patch({ email_enabled: checked })}
          />
          <ToggleRow title="Push" hint="Segera hadir" checked={values.push_enabled} disabled />
          <ToggleRow title="Chat" hint="Segera hadir" checked={values.chat_enabled} disabled />
          <ToggleRow title="Pager" hint="Segera hadir" checked={values.pager_enabled} disabled />
        </fieldset>

        <fieldset className="settings-fieldset">
          <legend>Jam tenang</legend>
          <ToggleRow
            title="Aktifkan jam tenang"
            hint="Alert non-critical ditahan selama jam ini"
            checked={values.quiet_hours_enabled}
            onChange={(checked) => patch({ quiet_hours_enabled: checked })}
          />
          <div className="settings-row-2">
            <label className="settings-field">
              Mulai
              <input
                type="time"
                value={values.quiet_start}
                disabled={!values.quiet_hours_enabled}
                onChange={(event) => patch({ quiet_start: event.target.value })}
              />
            </label>
            <label className="settings-field">
              Selesai
              <input
                type="time"
                value={values.quiet_end}
                disabled={!values.quiet_hours_enabled}
                onChange={(event) => patch({ quiet_end: event.target.value })}
              />
            </label>
          </div>
        </fieldset>

        <label className="settings-field">
          Zona waktu
          <input
            type="text"
            value={values.timezone}
            maxLength={64}
            placeholder="Asia/Jakarta"
            onChange={(event) => patch({ timezone: event.target.value })}
          />
        </label>

        {message && (
          <p role="alert" className="settings__error">
            {message}
          </p>
        )}
        {saved && !message && <p className="settings__saved">Preferensi tersimpan</p>}

        <div className="settings-form__actions">
          <button type="submit" className="btn btn--primary" disabled={mutation.isPending}>
            {mutation.isPending ? "Menyimpan..." : "Simpan"}
          </button>
        </div>
      </form>
    </section>
  );
}

function ToggleRow({
  title,
  hint,
  checked,
  disabled = false,
  onChange,
}: {
  title: string;
  hint: string;
  checked: boolean;
  disabled?: boolean;
  onChange?: (checked: boolean) => void;
}) {
  return (
    <label className="toggle-row">
      <span>
        <span className="toggle-row__title">{title}</span>
        <span className="toggle-row__hint">{hint}</span>
      </span>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange?.(event.target.checked)}
      />
    </label>
  );
}

function StatusPageSection() {
  const query = useQuery({
    queryKey: ["status-page", "settings"],
    queryFn: ({ signal }) => getStatusPageSettings(signal),
  });

  if (query.isPending) {
    return (
      <section className="monitor-card settings-card">
        <p className="settings__state">Memuat halaman status...</p>
      </section>
    );
  }
  if (query.isError) {
    return (
      <section className="monitor-card settings-card">
        <p role="alert" className="settings__state settings__state--error">
          {errorMessage(query.error)}
        </p>
      </section>
    );
  }
  return <StatusPageForm initial={query.data} />;
}

function StatusPageForm({ initial }: { initial: StatusPageSettings }) {
  const queryClient = useQueryClient();
  const [slug, setSlug] = useState(initial.slug ?? "");
  const [slugError, setSlugError] = useState<string | null>(null);

  const slugMutation = useMutation({
    mutationFn: (value: string | null) => updateStatusSlug(value),
    onSuccess: (data) => {
      queryClient.setQueryData(["status-page", "settings"], data);
    },
  });

  const visibilityMutation = useMutation({
    mutationFn: ({ id, show }: { id: number; show: boolean }) => updateMonitorVisibility(id, show),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["status-page", "settings"] });
    },
  });

  function handleSlugSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const normalized = normalizeSlug(slug);
    if (normalized !== null && !isValidSlug(normalized)) {
      setSlugError(
        "Gunakan huruf kecil, angka, atau tanda hubung. Maksimal 63 karakter, tidak boleh diawali atau diakhiri tanda hubung",
      );
      return;
    }
    setSlugError(null);
    slugMutation.mutate(normalized);
  }

  const slugMessage =
    slugError ?? (slugMutation.isError ? errorMessage(slugMutation.error) : null);

  return (
    <section className="monitor-card settings-card" aria-labelledby="status-title">
      <h2 id="status-title" className="settings-card__title">
        Halaman status
      </h2>
      <p className="settings-card__hint">
        Halaman publik yang menampilkan monitor yang kamu pilih. Kosongkan slug untuk menonaktifkannya.
      </p>

      <form className="settings-form" onSubmit={handleSlugSubmit}>
        <label className="settings-field">
          Slug
          <input
            type="text"
            value={slug}
            maxLength={63}
            placeholder="status-saya"
            onChange={(event) => {
              setSlug(event.target.value);
              setSlugError(null);
              slugMutation.reset();
            }}
          />
        </label>
        {slugMessage && (
          <p role="alert" className="settings__error">
            {slugMessage}
          </p>
        )}
        {slugMutation.isSuccess && !slugMessage && (
          <p className="settings__saved">Slug tersimpan</p>
        )}
        <div className="settings-form__actions">
          <button type="submit" className="btn btn--primary" disabled={slugMutation.isPending}>
            {slugMutation.isPending ? "Menyimpan..." : "Simpan slug"}
          </button>
        </div>
      </form>

      <div>
        <h3 className="settings-card__subtitle">Monitor yang ditampilkan</h3>
        {initial.monitors.length === 0 ? (
          <p className="settings__state">Belum ada monitor</p>
        ) : (
          initial.monitors.map((monitor) => (
            <label key={monitor.id} className="monitor-check">
              <span>{monitor.name}</span>
              <input
                type="checkbox"
                checked={monitor.show_on_status_page}
                disabled={visibilityMutation.isPending && visibilityMutation.variables?.id === monitor.id}
                onChange={(event) =>
                  visibilityMutation.mutate({ id: monitor.id, show: event.target.checked })
                }
              />
            </label>
          ))
        )}
        {visibilityMutation.isError && (
          <p role="alert" className="settings__error">
            {errorMessage(visibilityMutation.error)}
          </p>
        )}
      </div>
    </section>
  );
}
