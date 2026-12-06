import { z } from "zod";
import { apiRequest } from "./api";

export const alertLevelSchema = z.enum(["all", "incidents", "critical"]);
export type AlertLevel = z.infer<typeof alertLevelSchema>;

export const notificationPreferenceSchema = z.object({
  alert_level: alertLevelSchema,
  email_enabled: z.boolean(),
  push_enabled: z.boolean(),
  chat_enabled: z.boolean(),
  pager_enabled: z.boolean(),
  quiet_hours_enabled: z.boolean(),
  quiet_start: z.string(), // "HH:MM:SS" dari backend
  quiet_end: z.string(),
  timezone: z.string(),
});
export type NotificationPreference = z.infer<typeof notificationPreferenceSchema>;

export const monitorVisibilitySchema = z.object({
  id: z.number().int(),
  name: z.string(),
  show_on_status_page: z.boolean(),
});

export const statusPageSettingsSchema = z.object({
  slug: z.string().nullable(),
  monitors: z.array(monitorVisibilitySchema),
});
export type StatusPageSettings = z.infer<typeof statusPageSettingsSchema>;

const NOTIFICATION_PATH = "/notification-preferences";
const STATUS_PAGE_PATH = "/status-page/settings";

export function getNotificationPreferences(signal?: AbortSignal) {
  return apiRequest(NOTIFICATION_PATH, notificationPreferenceSchema, { signal });
}

export function updateNotificationPreferences(input: NotificationPreference) {
  return apiRequest(NOTIFICATION_PATH, notificationPreferenceSchema, {
    method: "PUT",
    body: input,
  });
}

export function getStatusPageSettings(signal?: AbortSignal) {
  return apiRequest(STATUS_PAGE_PATH, statusPageSettingsSchema, { signal });
}

export function updateStatusSlug(slug: string | null) {
  return apiRequest(STATUS_PAGE_PATH, statusPageSettingsSchema, {
    method: "PUT",
    body: { slug },
  });
}

export function updateMonitorVisibility(monitorId: number, show: boolean) {
  return apiRequest(`/status-page/monitors/${monitorId}`, monitorVisibilitySchema, {
    method: "PUT",
    body: { show },
  });
}

/** "22:00" dari input time -> "22:00:00" untuk backend. */
export function toApiTime(hhmm: string): string {
  return `${hhmm}:00`;
}

/** "22:00:00" dari backend -> "22:00" untuk input time. */
export function toFormTime(apiTime: string): string {
  return apiTime.slice(0, 5);
}

// Aturan ini hanya validasi di sisi klien. Backend tetap jadi penentu akhir.
const SLUG_PATTERN = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

/** Slug kosong berarti halaman status dinonaktifkan. */
export function normalizeSlug(raw: string): string | null {
  const trimmed = raw.trim().toLowerCase();
  return trimmed.length === 0 ? null : trimmed;
}

export function isValidSlug(slug: string): boolean {
  return SLUG_PATTERN.test(slug);
}
