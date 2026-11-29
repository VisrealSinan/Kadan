import { api } from "./api";

export const AUTH_REQUIRED_EVENT = "kadan:auth-required";
export const AUTH_CHANGED_EVENT = "kadan:auth-changed";

export interface OwnerAuthStatus {
  configured: boolean;
  authenticated: boolean;
  is_local: boolean;
  can_setup: boolean;
  session_id: string | null;
  password_updated_at: string | null;
}

export interface OwnerSession {
  id: string;
  label: string;
  client_ip: string | null;
  created_at: string;
  last_used_at: string;
  expires_at: string;
  current: boolean;
}

export function notifyAuthRequired(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(AUTH_REQUIRED_EVENT));
  }
}

export function notifyAuthChanged(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(AUTH_CHANGED_EVENT));
  }
}

export function getAuthStatus(): Promise<OwnerAuthStatus> {
  return api<OwnerAuthStatus>("/auth/status");
}

export async function setupOwnerPassword(password: string): Promise<OwnerAuthStatus> {
  const status = await api<OwnerAuthStatus>("/auth/setup", { password }, "POST");
  notifyAuthChanged();
  return status;
}

export async function loginOwner(
  password: string,
  label?: string,
): Promise<OwnerAuthStatus> {
  const status = await api<OwnerAuthStatus>(
    "/auth/login",
    label ? { password, label } : { password },
    "POST",
  );
  notifyAuthChanged();
  return status;
}

export async function logoutOwner(): Promise<void> {
  await api<{ ok: boolean }>("/auth/logout", {}, "POST");
  notifyAuthChanged();
}

export async function changeOwnerPassword(input: {
  current_password?: string;
  new_password: string;
  revoke_other_sessions: boolean;
}): Promise<OwnerAuthStatus> {
  const status = await api<OwnerAuthStatus>("/auth/password", input, "POST");
  notifyAuthChanged();
  return status;
}

export async function deleteOwnerPassword(): Promise<{
  configured: boolean;
  revoked: number;
}> {
  const result = await api<{ configured: boolean; revoked: number }>(
    "/auth/password",
    undefined,
    "DELETE",
  );
  notifyAuthChanged();
  return result;
}

export function listOwnerSessions(): Promise<OwnerSession[]> {
  return api<OwnerSession[]>("/auth/sessions");
}

export function revokeOwnerSession(sessionId: string): Promise<void> {
  return api<void>(`/auth/sessions/${encodeURIComponent(sessionId)}`, undefined, "DELETE");
}

export function revokeAllOwnerSessions(
  keepCurrent: boolean,
): Promise<{ revoked: number }> {
  const query = keepCurrent ? "?keep_current=true" : "";
  return api<{ revoked: number }>(`/auth/sessions${query}`, undefined, "DELETE");
}

export function formatSessionWhen(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
