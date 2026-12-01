import { api } from "./api";
import type { StatusTone } from "./ui";

export type WorkBucket = "default" | "working" | "snoozed" | "settled";
export type WorkPermissionMode = "ask" | "full_auto";

export interface WorkSettings {
  default_permission_mode: WorkPermissionMode;
  updated_at: string | null;
}

export function permissionModeOf(
  options: Record<string, unknown> | null | undefined,
  fallback: WorkPermissionMode = "full_auto",
): WorkPermissionMode {
  if (options?.permission_mode === "ask") return "ask";
  if (options?.permission_mode === "full_auto") return "full_auto";
  return fallback;
}
export type WorkRunStatus =
  | "idle"
  | "preparing"
  | "queued"
  | "running"
  | "waiting"
  | "completed"
  | "failed"
  | "interrupted"
  | "cancelled";

export type WorkMachineRole = "host" | "remote";
export type WorkMachineOS = "linux" | "windows" | "macos";
export type WorkMachineStatus = "online" | "offline";

export interface WorkMachine {
  id: string;
  display_name: string;
  role: WorkMachineRole;
  os: WorkMachineOS;
  hostname: string;
  app_version: string;
  status: WorkMachineStatus;
  online: boolean;
  harnesses: WorkHarness[];
  last_seen_at: string;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface WorkProject {
  id: string;
  title: string;
  root_path: string;
  machine_id?: string | null;
  machine_name?: string | null;
  machine_online?: boolean;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface WorkPendingRequest {
  id: string;
  kind: "question" | "approval";
  title: string;
  prompt: string;
  options: Record<string, unknown>[];
  tool_name: string | null;
  arguments: Record<string, unknown> | null;
  status: "pending" | "answered" | "cancelled";
  response: Record<string, unknown> | null;
  created_at: string;
  resolved_at: string | null;
}

export interface WorkThread {
  id: string;
  client_request_id: string | null;
  project_id: string;
  machine_id?: string | null;
  machine_name?: string | null;
  machine_online?: boolean;
  title: string;
  harness: string;
  model: string | null;
  model_options: Record<string, unknown>;
  run_status: WorkRunStatus;
  bucket: WorkBucket;
  snoozed_until: string | null;
  origin_agent_key: string | null;
  origin_conversation_id: string | null;
  origin_run_id: string | null;
  origin_participant_id?: string | null;
  harness_session_id: string | null;
  pending_requests: WorkPendingRequest[];
  error: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface WorkRun {
  id: string;
  thread_id: string;
  ordinal: number;
  mode: "send" | "steer" | "queue";
  prompt: string;
  images?: string[];
  status: WorkRunStatus;
  error: string | null;
  final_message: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface WorkActivityItem {
  id: string;
  thread_id: string;
  position: number;
  run_id: string | null;
  kind:
    | "user_message"
    | "assistant_message"
    | "reasoning"
    | "tool_call"
    | "tool_result"
    | "file_change"
    | "pending_request"
    | "status"
    | "error";
  text: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface WorkThreadDetail {
  thread: WorkThread;
  project: WorkProject | null;
  runs: WorkRun[];
  activity: WorkActivityItem[];
}

export interface WorkHarnessModel {
  id: string;
  label: string;
  description: string;
  options: Record<string, string[]>;
  default_options?: Record<string, string>;
}

export interface WorkHarnessAuth {
  status: "ready" | "sign_in_required" | "starting" | "waiting" | "verifying" | "unavailable" | "error";
  login_method: "device_code" | "oauth_code" | "api_key" | "browser" | "local" | "none";
  authorize_url: string | null;
  user_code: string | null;
  needs_code: boolean;
  account_label: string | null;
  message: string;
}

export interface WorkHarness {
  id: string;
  display_name: string;
  description: string;
  installed: boolean;
  auth_source?: "kadan" | "local" | "server" | "none" | null;
  auth: WorkHarnessAuth;
  models: WorkHarnessModel[];
  default_model: string | null;
  supports_steer: boolean;
  supports_resume: boolean;
  supports_approvals: boolean;
  supports_questions: boolean;
  supports_images?: boolean;
}

export interface FilesystemRoot {
  name: string;
  path: string;
}

export interface FilesystemEntry {
  name: string;
  path: string;
  is_git_repo?: boolean;
}

export interface FilesystemBrowseResponse {
  current_path: string;
  parent_path: string | null;
  entries: FilesystemEntry[];
  roots?: FilesystemRoot[];
  machine_id?: string | null;
}

export interface WorkBuckets {
  default: WorkThread[];
  working: WorkThread[];
  snoozed: WorkThread[];
  settled: WorkThread[];
}

export function groupThreadsByBucket(threads: WorkThread[], settledQuery = ""): WorkBuckets {
  const buckets: WorkBuckets = { default: [], working: [], snoozed: [], settled: [] };
  const needle = settledQuery.trim().toLowerCase();
  for (const thread of threads) {
    if (thread.bucket === "settled") {
      if (!needle || thread.title.toLowerCase().includes(needle) || thread.harness.toLowerCase().includes(needle)) {
        buckets.settled.push(thread);
      }
    } else if (thread.bucket === "working") {
      buckets.working.push(thread);
    } else if (thread.bucket === "snoozed") {
      buckets.snoozed.push(thread);
    } else {
      buckets.default.push(thread);
    }
  }
  return buckets;
}

export function isThreadActive(status: WorkRunStatus): boolean {
  return status === "preparing" || status === "queued" || status === "running" || status === "waiting";
}

export function pendingRequestsFor(thread: WorkThread): WorkPendingRequest[] {
  return thread.pending_requests.filter((req) => req.status === "pending");
}

export interface WorkContextUsage {
  used: number;
  limit: number;
  percent: number;
}

/** Latest context window usage reported in thread telemetry, if any. */
export function extractContextUsage(items: WorkActivityItem[]): WorkContextUsage | null {
  for (let i = items.length - 1; i >= 0; i--) {
    const telemetry = items[i]?.data?.telemetry;
    if (!telemetry || typeof telemetry !== "object") continue;
    const t = telemetry as Record<string, unknown>;
    const limit = Number(t.context_limit);
    const used = Number(t.stored_tokens ?? t.prompt_tokens);
    if (!Number.isFinite(limit) || limit <= 0 || !Number.isFinite(used) || used < 0) continue;
    const percent = Math.min(100, Math.max(0, Math.round((used / limit) * 100)));
    return { used, limit, percent };
  }
  return null;
}

export function formatCompactTokens(tokens: number): string {
  if (tokens >= 1_000_000) return `${(tokens / 1_000_000).toFixed(1)}M`;
  if (tokens >= 10_000) return `${Math.round(tokens / 1_000)}k`;
  if (tokens >= 1_000) return `${(tokens / 1_000).toFixed(1)}k`;
  return String(Math.round(tokens));
}

/** Merge existing and incoming activity slices by id, ordered by position ascending. */
export function mergeWorkActivity(
  existing: WorkActivityItem[],
  incoming: WorkActivityItem[],
): WorkActivityItem[] {
  if (existing.length === 0) return incoming;
  if (incoming.length === 0) return existing;
  const byId = new Map<string, { item: WorkActivityItem; order: number }>();
  let order = 0;
  for (const item of existing) {
    byId.set(item.id, { item, order: order++ });
  }
  for (const item of incoming) {
    const prev = byId.get(item.id);
    byId.set(item.id, { item, order: prev ? prev.order : order++ });
  }
  const merged = Array.from(byId.values());
  merged.sort((a, b) => {
    const posA = typeof a.item.position === "number" ? a.item.position : Number.NaN;
    const posB = typeof b.item.position === "number" ? b.item.position : Number.NaN;
    if (Number.isFinite(posA) && Number.isFinite(posB) && posA !== posB) {
      return posA - posB;
    }
    return a.order - b.order;
  });
  return merged.map((entry) => entry.item);
}

/** Hide internal telemetry status rows and merge adjacent reasoning items from the same run. */
export function coalesceWorkActivity(items: WorkActivityItem[]): WorkActivityItem[] {
  const result: WorkActivityItem[] = [];
  for (const item of items) {
    if (item.kind === "status" && (Boolean(item.data?.telemetry) || !item.text.trim())) {
      continue;
    }
    const prev = result[result.length - 1];
    if (
      item.kind === "reasoning" &&
      prev &&
      prev.kind === "reasoning" &&
      prev.run_id === item.run_id
    ) {
      const streaming = Boolean(item.data?.streaming);
      result[result.length - 1] = {
        ...prev,
        text: prev.text + item.text,
        data: streaming ? { ...prev.data, streaming: true } : { ...prev.data, streaming: false },
      };
      continue;
    }
    result.push(item);
  }
  return result;
}

/** First non-empty line of a reasoning block, trimmed for collapsed summaries. */
export function reasoningPreview(text: string): string {
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (line) return line;
  }
  return "";
}

/** The status pill tone for a task or routine run. */
export function runStatusTone(status: WorkRunStatus): StatusTone {
  switch (status) {
    case "preparing":
    case "queued":
    case "running":
      return "busy";
    case "waiting":
      return "warn";
    case "completed":
      return "ok";
    case "failed":
      return "problem";
    default:
      return "muted";
  }
}

export function workStatusLabel(status: WorkRunStatus): string {
  switch (status) {
    case "preparing":
      return "Preparing";
    case "queued":
      return "Queued";
    case "running":
      return "Working";
    case "waiting":
      return "Needs input";
    case "completed":
      return "Done";
    case "failed":
      return "Failed";
    case "interrupted":
      return "Stopped";
    case "cancelled":
      return "Cancelled";
    default:
      return "Ready";
  }
}

/** What a coding tool needs next, which picks its status and its one button. */
export type HarnessStatusKind =
  | "ready"
  | "sign_in"
  | "signing_in"
  | "failed"
  | "missing"
  | "model_needed"
  | "getting_ready"
  | "offline";

export interface HarnessStatus {
  kind: HarnessStatusKind;
  label: string;
  tone: StatusTone;
}

function isSigningIn(auth: WorkHarnessAuth): boolean {
  return auth.status === "starting" || auth.status === "waiting" || auth.status === "verifying";
}

/** The one status a coding tool shows, worded as what to do next. */
export function harnessStatus(auth: WorkHarnessAuth, installed: boolean): HarnessStatus {
  if (auth.login_method === "local") {
    if (!installed) return { kind: "offline", label: "Can't connect", tone: "problem" };
    if (auth.status === "ready") return { kind: "ready", label: "Ready", tone: "ok" };
    if (isSigningIn(auth)) return { kind: "getting_ready", label: "Getting ready…", tone: "busy" };
    if (auth.status === "error") return { kind: "failed", label: "Couldn't get ready", tone: "problem" };
    return { kind: "model_needed", label: "AI model needed", tone: "warn" };
  }
  if (!installed || auth.status === "unavailable") {
    return { kind: "missing", label: "Not on this computer yet", tone: "muted" };
  }
  if (auth.status === "ready") return { kind: "ready", label: "Ready", tone: "ok" };
  if (isSigningIn(auth)) return { kind: "signing_in", label: "Signing in…", tone: "busy" };
  if (auth.status === "error") return { kind: "failed", label: "Couldn't sign in", tone: "problem" };
  return { kind: "sign_in", label: "Sign in needed", tone: "warn" };
}

export function harnessAuthLabel(auth: WorkHarnessAuth, installed: boolean): string {
  return harnessStatus(auth, installed).label;
}

export function encodeModelSelection(harnessId: string, modelId: string | null): string {
  return `${harnessId}::${modelId ?? ""}`;
}

export function decodeModelSelection(value: string): { harness: string; model: string | null } {
  const sep = value.indexOf("::");
  if (sep < 0) return { harness: value, model: null };
  const harness = value.slice(0, sep);
  const model = value.slice(sep + 2) || null;
  return { harness, model };
}

export function formatSnoozeLabel(iso: string | null): string {
  if (!iso) return "";
  const target = new Date(iso);
  if (Number.isNaN(target.getTime())) return "";
  const diffMs = target.getTime() - Date.now();
  if (diffMs <= 0) return "Waking soon";
  const mins = Math.round(diffMs / 60000);
  if (mins < 60) return `In ${mins}m`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `In ${hrs}h`;
  return target.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** Remaining snooze time such as "45m", "2h" or "3d"; null once it is due. */
export function snoozeRemaining(iso: string | null, now = Date.now()): string | null {
  if (!iso) return null;
  const target = new Date(iso).getTime();
  if (Number.isNaN(target)) return null;
  const mins = Math.ceil((target - now) / 60000);
  if (mins <= 0) return null;
  if (mins < 60) return `${mins}m`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs}h`;
  return `${Math.round(hrs / 24)}d`;
}

/** Compact sidebar timestamp: "now", "5m", "3h", "2d", "4w", then a date. */
export function relativeTime(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const mins = Math.floor((now - then) / 60000);
  if (mins < 1) return "now";
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d`;
  if (days < 35) return `${Math.floor(days / 7)}w`;
  return new Date(then).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** Two-letter project badge, e.g. "Kadan" → "KA", "my-app" → "MA". */
export function projectInitials(title: string): string {
  const words = title.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase();
  return (words[0] ?? title).slice(0, 2).toUpperCase() || "?";
}

export function projectHue(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  return hash % 360;
}

export function harnessMachineStatus(
  harness: WorkHarness,
): { label: string; tone: "ok" | "warn" | "muted" } {
  const local = harness.auth.login_method === "local" || harness.id === "inkling";
  const status = harnessStatus(local ? { ...harness.auth, login_method: "local" } : harness.auth, harness.installed);
  if (status.kind === "missing") return { label: "Not installed yet", tone: "muted" };
  if (status.kind === "offline") return { label: status.label, tone: "muted" };
  return { label: status.label, tone: status.tone === "ok" ? "ok" : "warn" };
}

export function describeHarnessUnavailableOnMachine(
  harness: WorkHarness | null | undefined,
  machineName?: string | null,
): string | null {
  if (!harness || harness.auth.status === "ready") return null;
  const target = machineName ? ` on ${machineName}` : "";
  if (harness.auth.login_method === "local" || harness.id === "inkling") {
    return `${harness.display_name || "Inkling"} isn't ready${target}.`;
  }
  if (!harness.installed || harness.auth.status === "unavailable") {
    return `${harness.display_name} is not installed${target}.`;
  }
  return `${harness.display_name} is not signed in${target}.`;
}

export function formatMachineOs(os: WorkMachineOS): string {
  if (os === "windows") return "Windows";
  if (os === "macos") return "macOS";
  return "Linux";
}

export function matchesThreadQuery(
  thread: WorkThread,
  query: string,
  projectTitle = "",
  machineName = "",
): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  const computer = (machineName || thread.machine_name || "").toLowerCase();
  return (
    thread.title.toLowerCase().includes(needle) ||
    thread.harness.toLowerCase().includes(needle) ||
    projectTitle.toLowerCase().includes(needle) ||
    computer.includes(needle)
  );
}

export function parseWorkHash(hash: string): string | null {
  const match = /^#work\/([0-9a-fA-F-]{8,64})$/.exec(hash.trim());
  return match ? match[1] : null;
}

export const listWorkMachines = () => api<WorkMachine[]>("/work/machines");
export const updateWorkMachine = (
  id: string,
  body: { display_name: string; expected_version: number },
) => api<WorkMachine>(`/work/machines/${encodeURIComponent(id)}`, body, "PUT");
export const deleteWorkMachine = (id: string) =>
  api<void>(`/work/machines/${encodeURIComponent(id)}`, undefined, "DELETE");
export const revokeWorkMachine = (id: string) =>
  api<{ revoked: number }>(`/work/machines/${encodeURIComponent(id)}/revoke`, {}, "POST");
export const listWorkMachineHarnesses = (machineId: string) =>
  api<WorkHarness[]>(`/work/machines/${encodeURIComponent(machineId)}/harnesses`);

export const listWorkProjects = (machineId?: string) =>
  api<WorkProject[]>(
    `/work/projects${machineId ? `?machine_id=${encodeURIComponent(machineId)}` : ""}`,
  );
export const createWorkProject = (body: {
  title?: string | null;
  root_path: string;
  machine_id?: string | null;
}) => api<WorkProject>("/work/projects", body, "POST");
export const updateWorkProject = (
  id: string,
  body: { title?: string; expected_version: number },
) => api<WorkProject>(`/work/projects/${encodeURIComponent(id)}`, body, "PUT");
export const deleteWorkProject = (id: string, force = false) =>
  api<void>(`/work/projects/${encodeURIComponent(id)}${force ? "?force=true" : ""}`, undefined, "DELETE");

export const browseWorkFilesystem = (path?: string, machineId?: string) => {
  const query = path ? `?path=${encodeURIComponent(path)}` : "";
  if (machineId) {
    return api<FilesystemBrowseResponse>(
      `/work/machines/${encodeURIComponent(machineId)}/filesystem/browse${query}`,
    );
  }
  return api<FilesystemBrowseResponse>(`/work/filesystem/browse${query}`);
};

export const listWorkHarnesses = (machineId?: string) =>
  machineId
    ? listWorkMachineHarnesses(machineId)
    : api<WorkHarness[]>("/work/harnesses");
export const startHarnessSignIn = (harnessId: string) =>
  api<WorkHarnessAuth>(`/work/harnesses/${encodeURIComponent(harnessId)}/sign-in`, {}, "POST");
export const getHarnessSignIn = (harnessId: string) =>
  api<WorkHarnessAuth>(`/work/harnesses/${encodeURIComponent(harnessId)}/sign-in`);
export const submitHarnessSignIn = (
  harnessId: string,
  body: { code?: string; credential?: string; account_label?: string },
) => api<WorkHarnessAuth>(`/work/harnesses/${encodeURIComponent(harnessId)}/sign-in/submit`, body, "POST");
export const signOutHarness = (harnessId: string) =>
  api<WorkHarnessAuth>(`/work/harnesses/${encodeURIComponent(harnessId)}/sign-in`, undefined, "DELETE");

export const getWorkSettings = () => api<WorkSettings>("/work/settings");
export const updateWorkSettings = (body: { default_permission_mode: WorkPermissionMode }) =>
  api<WorkSettings>("/work/settings", body, "PUT");

export const listWorkThreads = () => api<WorkThread[]>("/work/threads");
export const createWorkThread = (body: {
  project_id: string;
  machine_id?: string | null;
  title?: string | null;
  harness: string;
  model?: string | null;
  model_options?: Record<string, unknown>;
  prompt?: string | null;
  images?: string[];
}) => api<WorkThread>("/work/threads", body, "POST");
export const getWorkThreadDetail = (id: string) =>
  api<WorkThreadDetail>(`/work/threads/${encodeURIComponent(id)}`);
export const listWorkActivity = (
  id: string,
  params?: { after_position?: number; before_position?: number; tail?: boolean; limit?: number },
) => {
  const query = new URLSearchParams();
  if (params?.after_position !== undefined) query.set("after_position", String(params.after_position));
  if (params?.before_position !== undefined) query.set("before_position", String(params.before_position));
  if (params?.tail) query.set("tail", "true");
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return api<WorkActivityItem[]>(`/work/threads/${encodeURIComponent(id)}/activity${suffix}`);
};
export const updateWorkThread = (
  id: string,
  body: {
    title?: string;
    harness?: string;
    model?: string | null;
    model_options?: Record<string, unknown>;
    expected_version: number;
  },
) => api<WorkThread>(`/work/threads/${encodeURIComponent(id)}`, body, "PUT");
export const deleteWorkThread = (id: string) =>
  api<void>(`/work/threads/${encodeURIComponent(id)}`, undefined, "DELETE");
export const organizeWorkThread = (
  id: string,
  body: { action: "default" | "snooze" | "settle" | "unsettle"; snooze_minutes?: number; snoozed_until?: string },
) => api<WorkThread>(`/work/threads/${encodeURIComponent(id)}/organize`, body, "POST");
export const sendWorkMessage = (
  id: string,
  body: { prompt: string; mode: "send" | "steer" | "queue"; images?: string[] },
) => api<WorkRun>(`/work/threads/${encodeURIComponent(id)}/runs`, body, "POST");
export const interruptWorkThread = (id: string) =>
  api<WorkThread>(`/work/threads/${encodeURIComponent(id)}/interrupt`, {}, "POST");
export const respondWorkPendingRequest = (
  threadId: string,
  requestId: string,
  response: Record<string, unknown>,
) =>
  api<WorkThread>(
    `/work/threads/${encodeURIComponent(threadId)}/pending-requests/${encodeURIComponent(requestId)}/respond`,
    { response },
    "POST",
  );
