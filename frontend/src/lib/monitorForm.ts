export interface MonitorFormValues {
  name: string;
  url: string;
  intervalSeconds: string;
  timeoutSeconds: string;
  expectedStatusCode: string;
}

export type MonitorFormErrors = Partial<Record<keyof MonitorFormValues, string>>;

export interface MonitorPayload {
  name: string;
  url: string;
  check_interval_seconds: number;
  timeout_seconds: number;
  expected_status_code: number;
}

// Harus sama dengan batasan di app/schemas/monitor.py.
export const MONITOR_LIMITS = {
  nameMaxLength: 100,
  interval: { min: 30, max: 86_400 },
  timeout: { min: 1, max: 60 },
  expectedStatus: { min: 100, max: 599 },
} as const;

export function emptyValues(): MonitorFormValues {
  return {
    name: "",
    url: "",
    intervalSeconds: "60",
    timeoutSeconds: "10",
    expectedStatusCode: "200",
  };
}

export function valuesFromMonitor(monitor: {
  name: string;
  url: string;
  check_interval_seconds: number;
  timeout_seconds: number;
  expected_status_code: number;
}): MonitorFormValues {
  return {
    name: monitor.name,
    url: monitor.url,
    intervalSeconds: String(monitor.check_interval_seconds),
    timeoutSeconds: String(monitor.timeout_seconds),
    expectedStatusCode: String(monitor.expected_status_code),
  };
}

function parseInteger(raw: string): number | null {
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const parsed = Number(trimmed);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

function isHttpUrl(raw: string): boolean {
  try {
    const url = new URL(raw.trim());
    return url.protocol === "http:" || url.protocol === "https:";
  } catch {
    return false;
  }
}

function inRange(value: number | null, min: number, max: number): value is number {
  return value !== null && value >= min && value <= max;
}

export function validateMonitorForm(values: MonitorFormValues): MonitorFormErrors {
  const errors: MonitorFormErrors = {};

  const name = values.name.trim();
  if (name.length === 0) {
    errors.name = "Nama wajib diisi";
  } else if (name.length > MONITOR_LIMITS.nameMaxLength) {
    errors.name = `Maksimal ${MONITOR_LIMITS.nameMaxLength} karakter`;
  }

  if (!isHttpUrl(values.url)) {
    errors.url = "URL harus diawali http:// atau https://";
  }

  const interval = parseInteger(values.intervalSeconds);
  const { min: intervalMin, max: intervalMax } = MONITOR_LIMITS.interval;
  if (!inRange(interval, intervalMin, intervalMax)) {
    errors.intervalSeconds = `Antara ${intervalMin} dan ${intervalMax} detik`;
  }

  const timeout = parseInteger(values.timeoutSeconds);
  const { min: timeoutMin, max: timeoutMax } = MONITOR_LIMITS.timeout;
  if (!inRange(timeout, timeoutMin, timeoutMax)) {
    errors.timeoutSeconds = `Antara ${timeoutMin} dan ${timeoutMax} detik`;
  } else if (interval !== null && timeout > interval) {
    errors.timeoutSeconds = "Tidak boleh melebihi interval";
  }

  const status = parseInteger(values.expectedStatusCode);
  const { min: statusMin, max: statusMax } = MONITOR_LIMITS.expectedStatus;
  if (!inRange(status, statusMin, statusMax)) {
    errors.expectedStatusCode = `Antara ${statusMin} dan ${statusMax}`;
  }

  return errors;
}

function requireInteger(raw: string): number {
  const parsed = parseInteger(raw);
  if (parsed === null) {
    throw new Error(`Bukan angka bulat: ${raw}`);
  }
  return parsed;
}

/** Hanya dipanggil setelah validateMonitorForm mengembalikan objek kosong. */
export function toMonitorPayload(values: MonitorFormValues): MonitorPayload {
  if (Object.keys(validateMonitorForm(values)).length > 0) {
    throw new Error("Form monitor belum valid");
  }
  return {
    name: values.name.trim(),
    url: values.url.trim(),
    check_interval_seconds: requireInteger(values.intervalSeconds),
    timeout_seconds: requireInteger(values.timeoutSeconds),
    expected_status_code: requireInteger(values.expectedStatusCode),
  };
}
