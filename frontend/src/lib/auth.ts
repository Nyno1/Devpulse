import { z } from "zod";
import { apiRequest, clearToken, getToken, setToken } from "./api";
import { loginResponseSchema } from "./schemas";

export interface LoginInput {
  email: string;
  password: string;
}

export async function login(input: LoginInput, signal?: AbortSignal): Promise<void> {
  const response = await apiRequest("/auth/login", loginResponseSchema, {
    method: "POST",
    body: input,
    signal,
  });
  setToken(response.access_token);
}

export async function logout(): Promise<void> {
  try {
    await apiRequest("/auth/logout", z.unknown(), { method: "POST" });
  } catch {
    // Token mungkin sudah kedaluwarsa. Token lokal tetap dihapus di bawah.
  } finally {
    clearToken();
  }
}

/** Membaca waktu kedaluwarsa dari JWT tanpa memanggil server. */
export function isAuthenticated(now: number = Date.now()): boolean {
  const token = getToken();
  if (!token) {
    return false;
  }
  const expiry = readExpiry(token);
  return expiry !== null && expiry * 1000 > now;
}

function readExpiry(token: string): number | null {
  const payloadSegment = token.split(".")[1];
  if (!payloadSegment) {
    return null;
  }
  try {
    const base64 = payloadSegment.replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
    const payload: unknown = JSON.parse(atob(padded));
    if (typeof payload === "object" && payload !== null && "exp" in payload) {
      return typeof payload.exp === "number" ? payload.exp : null;
    }
    return null;
  } catch {
    return null;
  }
}
