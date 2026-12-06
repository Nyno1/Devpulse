import { z } from "zod";
import { apiRequest } from "./api";
import type { MonitorPayload } from "./monitorForm";

// Prefix ini harus sama dengan yang dipakai endpoints.ts (router ada di /api/v1).
const MONITORS_PATH = "/monitors";

// Respons mutasi hanya dipakai untuk invalidasi cache, jadi tidak perlu diparse penuh.
const anyResponse = z.unknown();

export function createMonitor(payload: MonitorPayload, signal?: AbortSignal): Promise<unknown> {
  return apiRequest(MONITORS_PATH, anyResponse, { method: "POST", body: payload, signal });
}

export function updateMonitor(
  id: number,
  payload: MonitorPayload,
  signal?: AbortSignal,
): Promise<unknown> {
  return apiRequest(`${MONITORS_PATH}/${id}`, anyResponse, {
    method: "PATCH",
    body: payload,
    signal,
  });
}

export function setMonitorEnabled(
  id: number,
  enabled: boolean,
  signal?: AbortSignal,
): Promise<unknown> {
  const action = enabled ? "enable" : "disable";
  return apiRequest(`${MONITORS_PATH}/${id}/${action}`, anyResponse, {
    method: "POST",
    signal,
  });
}

// Backend membalas 204 No Content. Pastikan apiRequest menangani body kosong.
export function deleteMonitor(id: number, signal?: AbortSignal): Promise<unknown> {
  return apiRequest(`${MONITORS_PATH}/${id}`, anyResponse, { method: "DELETE", signal });
}
