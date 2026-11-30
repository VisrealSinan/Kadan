import { agentPath, api } from "./api";
import type { PetExpressionState } from "./types";
import type { PetState } from "./pet";

export type RecurringCadence = "interval" | "daily" | "weekdays" | "weekly" | "monthly";
export type RoutineRunSource = "routine" | "heartbeat";
export type RoutineRunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type RoutineRunBucket = "running" | "settled";
export type RoutineRunEventKind = "work" | "t3" | "image" | "group_chat" | "system";
export type RoutineBucket = "upcoming" | "later";

export interface OnceExactSchedule {
  kind: "once_exact";
  local_datetime: string;
  timezone?: string | null;
}

export interface OnceTimerSchedule {
  kind: "once_timer";
  duration_seconds: number;
  run_at?: string | null;
}

export interface RecurringFixedSchedule {
  kind: "recurring_fixed";
  cadence: RecurringCadence;
  interval_minutes?: number | null;
  time_of_day?: string | null;
  weekdays?: number[] | null;
  day_of_month?: number | null;
  timezone?: string | null;
}

export interface RecurringFuzzySchedule {
  kind: "recurring_fuzzy";
  cadence: RecurringCadence;
  interval_minutes?: number | null;
  time_of_day?: string | null;
  weekdays?: number[] | null;
  day_of_month?: number | null;
  timezone?: string | null;
  jitter_minutes: number;
}

export type RoutineSchedule =
  | OnceExactSchedule
  | OnceTimerSchedule
  | RecurringFixedSchedule
  | RecurringFuzzySchedule;

export interface RoutineView {
  id: string;
  agent_key: string;
  title: string;
  instructions: string;
  schedule: RoutineSchedule;
  schedule_summary: string;
  only_when_idle: boolean;
  next_run_at: string;
  next_run_local: string;
  bucket: RoutineBucket;
  last_run_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface RoutineListResponse {
  host_timezone: string;
  items: RoutineView[];
}

export interface RoutineRunSummary {
  id: string;
  source: RoutineRunSource;
  routine_id: string | null;
  routine_title_snapshot: string;
  trigger_reason: string;
  scheduled_for: string | null;
  status: RoutineRunStatus;
  error: string | null;
  error_seen_at: string | null;
  posted_to_primary_chat: boolean;
  primary_chat_message_ids: string[];
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RoutineDetailResponse {
  routine: RoutineView;
  host_timezone: string;
  recent_runs: RoutineRunSummary[];
}

export interface RoutineRunListResponse {
  items: RoutineRunSummary[];
  total: number;
  has_more: boolean;
  next_cursor: string | null;
  unread_failed_count: number;
}

export interface RoutineAuditEntry {
  kind: "assistant" | "tool_call" | "tool_result" | "event" | "observation";
  created_at: string;
  content: string | null;
  attachment_ids: string[];
  call_id: string | null;
  tool: string | null;
  arguments: Record<string, unknown> | null;
  name: string | null;
  data: Record<string, unknown> | unknown[] | null;
}

export interface RoutineRunEventSummary {
  id: string;
  kind: RoutineRunEventKind;
  content: string;
  created_at: string;
  consumed_at: string | null;
}

export interface RoutineRunDetail extends RoutineRunSummary {
  instructions_snapshot: string;
  routine_exists: boolean;
  error_details: string | null;
  transcript: RoutineAuditEntry[];
  events: RoutineRunEventSummary[];
}

export interface RoutineRunAcknowledgeResponse {
  run: RoutineRunSummary;
  unread_failed_count: number;
}

export interface AgentHeartbeatView {
  pet_expression?: PetExpressionState | null;
  agent_key: string;
  pulsing: boolean;
  pulse_until: string | null;
  last_heartbeat_at: string | null;
  last_wake_at: string | null;
  last_decision_reason: string | null;
}

export interface RoutineCreateInput {
  title?: string | null;
  instructions: string;
  schedule: RoutineSchedule;
  only_when_idle?: boolean;
}

export interface RoutineUpdateInput {
  title?: string | null;
  instructions?: string;
  schedule?: RoutineSchedule;
  only_when_idle?: boolean;
  expected_version?: number;
}

export interface ListRoutineRunsOptions {
  bucket?: RoutineRunBucket;
  routineId?: string;
  status?: RoutineRunStatus;
  source?: RoutineRunSource;
  q?: string;
  limit?: number;
  cursor?: string | null;
}

export type RoutineTimingMode = "once_exact" | "once_timer" | "recurring";
export type TimerUnit = "minutes" | "hours";
export type IntervalUnit = "minutes" | "hours";

export interface RoutineScheduleFormState {
  mode: RoutineTimingMode;
  date: string;
  time: string;
  timerAmount: number;
  timerUnit: TimerUnit;
  cadence: RecurringCadence;
  intervalAmount: number;
  intervalUnit: IntervalUnit;
  weekdays: number[];
  dayOfMonth: number;
  fuzzy: boolean;
  jitterMinutes: number;
}

export const WEEKDAY_CHIPS: readonly { day: number; short: string; label: string }[] = [
  { day: 0, short: "Mon", label: "Monday" },
  { day: 1, short: "Tue", label: "Tuesday" },
  { day: 2, short: "Wed", label: "Wednesday" },
  { day: 3, short: "Thu", label: "Thursday" },
  { day: 4, short: "Fri", label: "Friday" },
  { day: 5, short: "Sat", label: "Saturday" },
  { day: 6, short: "Sun", label: "Sunday" },
];

export const DEFAULT_FUZZY_JITTER_MINUTES = 10;
const MAX_TIMER_SECONDS = 31_536_000;
const MAX_INTERVAL_MINUTES = 43_200;
const MAX_JITTER_MINUTES = 180;

// ── API Client Functions ─────────────────────────────────────────────────────

export function listRoutines(agentKey: string, q = ""): Promise<RoutineListResponse> {
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  const suffix = params.toString() ? `?${params}` : "";
  return api<RoutineListResponse>(`${agentPath(agentKey)}/routines${suffix}`);
}

export function createRoutine(agentKey: string, body: RoutineCreateInput): Promise<RoutineView> {
  return api<RoutineView>(`${agentPath(agentKey)}/routines`, body, "POST");
}

export function getRoutine(agentKey: string, routineId: string): Promise<RoutineDetailResponse> {
  return api<RoutineDetailResponse>(
    `${agentPath(agentKey)}/routines/${encodeURIComponent(routineId)}`,
  );
}

export function updateRoutine(
  agentKey: string,
  routineId: string,
  body: RoutineUpdateInput,
): Promise<RoutineView> {
  return api<RoutineView>(
    `${agentPath(agentKey)}/routines/${encodeURIComponent(routineId)}`,
    body,
    "PUT",
  );
}

export function cancelRoutine(
  agentKey: string,
  routineId: string,
  expectedVersion?: number,
): Promise<void> {
  const params = new URLSearchParams();
  if (expectedVersion !== undefined) params.set("expected_version", String(expectedVersion));
  const suffix = params.toString() ? `?${params}` : "";
  return api<void>(
    `${agentPath(agentKey)}/routines/${encodeURIComponent(routineId)}${suffix}`,
    undefined,
    "DELETE",
  );
}

export function listRoutineRuns(
  agentKey: string,
  options: ListRoutineRunsOptions = {},
): Promise<RoutineRunListResponse> {
  const params = new URLSearchParams();
  if (options.bucket) params.set("bucket", options.bucket);
  if (options.routineId) params.set("routine_id", options.routineId);
  if (options.status) params.set("status", options.status);
  if (options.source) params.set("source", options.source);
  if (options.q?.trim()) params.set("q", options.q.trim());
  if (options.limit !== undefined) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const suffix = params.toString() ? `?${params}` : "";
  return api<RoutineRunListResponse>(`${agentPath(agentKey)}/routine-runs${suffix}`);
}

export function getRoutineRun(agentKey: string, runId: string): Promise<RoutineRunDetail> {
  return api<RoutineRunDetail>(
    `${agentPath(agentKey)}/routine-runs/${encodeURIComponent(runId)}`,
  );
}

export function stopRoutineRun(agentKey: string, runId: string): Promise<RoutineRunSummary> {
  return api<RoutineRunSummary>(
    `${agentPath(agentKey)}/routine-runs/${encodeURIComponent(runId)}/stop`,
    {},
    "POST",
  );
}

export function acknowledgeRoutineRun(
  agentKey: string,
  runId: string,
): Promise<RoutineRunAcknowledgeResponse> {
  return api<RoutineRunAcknowledgeResponse>(
    `${agentPath(agentKey)}/routine-runs/${encodeURIComponent(runId)}/acknowledge`,
    {},
    "POST",
  );
}

export function getHeartbeatState(agentKey: string): Promise<AgentHeartbeatView> {
  return api<AgentHeartbeatView>(`${agentPath(agentKey)}/heartbeat`);
}

// ── Pure Status & Schedule Helpers ───────────────────────────────────────────

export function isRoutineRunActive(status: RoutineRunStatus): boolean {
  return status === "queued" || status === "running";
}

export function isRecurringSchedule(schedule: RoutineSchedule): boolean {
  return schedule.kind === "recurring_fixed" || schedule.kind === "recurring_fuzzy";
}

export function isFuzzySchedule(schedule: RoutineSchedule): boolean {
  return schedule.kind === "recurring_fuzzy";
}

export function routineRunStatusLabel(status: RoutineRunStatus): string {
  switch (status) {
    case "queued":
      return "Queued";
    case "running":
      return "Running";
    case "completed":
      return "Done";
    case "failed":
      return "Failed";
    case "cancelled":
      return "Cancelled";
  }
}

export function routineSourceLabel(source: RoutineRunSource): string {
  return source === "heartbeat" ? "Heartbeat" : "Scheduled routine";
}

export function routineEventKindLabel(kind: RoutineRunEventKind): string {
  switch (kind) {
    case "work":
      return "Work update";
    case "t3":
      return "Task update";
    case "image":
      return "Image update";
    case "group_chat":
      return "Group chat update";
    case "system":
      return "System update";
  }
}

export function formatAuditToolName(tool: string | null | undefined): string {
  if (!tool || !tool.trim()) return "Action";
  const cleaned = tool
    .trim()
    .replace(/[._-]+/g, " ")
    .replace(/\s+/g, " ");
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

export function formatClock12h(timeOfDay: string): string {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(timeOfDay.trim());
  if (!match) return timeOfDay;
  const hour = Number(match[1]);
  const minute = match[2];
  const suffix = hour < 12 ? "AM" : "PM";
  const hour12 = hour % 12 || 12;
  return `${hour12}:${minute} ${suffix}`;
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

function formatDateYmd(date: Date): string {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

function formatTimeHm(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

interface CalendarDay {
  year: number;
  month: number;
  day: number;
}

function calendarDayInZone(date: Date, timeZone?: string): CalendarDay {
  try {
    const formatter = new Intl.DateTimeFormat("en-CA", {
      ...(timeZone ? { timeZone } : {}),
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
    const parts = formatter.formatToParts(date);
    const year = Number(parts.find((p) => p.type === "year")?.value);
    const month = Number(parts.find((p) => p.type === "month")?.value);
    const day = Number(parts.find((p) => p.type === "day")?.value);
    if (Number.isFinite(year) && Number.isFinite(month) && Number.isFinite(day)) {
      return { year, month, day };
    }
  } catch {
    // Fall back to local timezone when a custom timezone string is unsupported.
  }
  return {
    year: date.getFullYear(),
    month: date.getMonth() + 1,
    day: date.getDate(),
  };
}

function shiftCalendarDay(day: CalendarDay, deltaDays: number): CalendarDay {
  const shifted = new Date(Date.UTC(day.year, day.month - 1, day.day + deltaDays));
  return {
    year: shifted.getUTCFullYear(),
    month: shifted.getUTCMonth() + 1,
    day: shifted.getUTCDate(),
  };
}

function sameCalendarDay(a: CalendarDay, b: CalendarDay): boolean {
  return a.year === b.year && a.month === b.month && a.day === b.day;
}

function formatTimeInZone(date: Date, timeZone?: string): string {
  try {
    return date.toLocaleTimeString("en-US", {
      ...(timeZone ? { timeZone } : {}),
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
    });
  } catch {
    return date.toLocaleTimeString("en-US", {
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
    });
  }
}

function formatShortDateInZone(date: Date, includeYear: boolean, timeZone?: string): string {
  const options: Intl.DateTimeFormatOptions = {
    ...(timeZone ? { timeZone } : {}),
    month: "short",
    day: "numeric",
    ...(includeYear ? { year: "numeric" } : {}),
  };
  try {
    return date.toLocaleDateString("en-US", options);
  } catch {
    return date.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      ...(includeYear ? { year: "numeric" } : {}),
    });
  }
}

function formatWeekdayDateInZone(date: Date, includeYear: boolean, timeZone?: string): string {
  const options: Intl.DateTimeFormatOptions = {
    ...(timeZone ? { timeZone } : {}),
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(includeYear ? { year: "numeric" } : {}),
  };
  try {
    return date.toLocaleDateString("en-US", options);
  } catch {
    return date.toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      ...(includeYear ? { year: "numeric" } : {}),
    });
  }
}

/** Plain-language next fire time such as "In 42 min", "Today 8:00 PM", or "Tomorrow 8:00 AM". */
export function formatRoutineNextRun(
  routine: Pick<RoutineView, "next_run_at" | "schedule">,
  hostTimezone?: string | null,
  now = Date.now(),
): string {
  const target = new Date(routine.next_run_at);
  if (Number.isNaN(target.getTime())) return "";

  const diffMs = target.getTime() - now;
  if (diffMs <= 30_000) {
    return diffMs < -120_000 ? "Due soon" : "Any moment";
  }
  if (diffMs < 60 * 60 * 1000) {
    const mins = Math.max(1, Math.round(diffMs / 60_000));
    return `In ${mins} min`;
  }

  const scheduleTz =
    "timezone" in routine.schedule && routine.schedule.timezone
      ? routine.schedule.timezone
      : undefined;
  const displayTz = scheduleTz ?? hostTimezone ?? undefined;
  const nowDate = new Date(now);
  const today = calendarDayInZone(nowDate, displayTz);
  const tomorrow = shiftCalendarDay(today, 1);
  const targetDay = calendarDayInZone(target, displayTz);
  const clock = formatTimeInZone(target, displayTz);

  if (sameCalendarDay(targetDay, today)) {
    return `Today ${clock}`;
  }
  if (sameCalendarDay(targetDay, tomorrow)) {
    return `Tomorrow ${clock}`;
  }
  const sameYear = targetDay.year === today.year;
  return `${formatWeekdayDateInZone(target, !sameYear, displayTz)} · ${clock}`;
}

/** Plain-language timestamp for past or running routine runs. */
export function formatRunTimestamp(
  iso: string | null | undefined,
  hostTimezone?: string | null,
  now = Date.now(),
): string {
  if (!iso) return "";
  const target = new Date(iso);
  if (Number.isNaN(target.getTime())) return "";

  const diffMs = now - target.getTime();
  if (diffMs >= 0 && diffMs < 60_000) return "Just now";
  if (diffMs >= 60_000 && diffMs < 60 * 60 * 1000) {
    const mins = Math.floor(diffMs / 60_000);
    return `${mins} min ago`;
  }

  const displayTz = hostTimezone ?? undefined;
  const nowDate = new Date(now);
  const today = calendarDayInZone(nowDate, displayTz);
  const yesterday = shiftCalendarDay(today, -1);
  const targetDay = calendarDayInZone(target, displayTz);
  const clock = formatTimeInZone(target, displayTz);

  if (sameCalendarDay(targetDay, today)) {
    return `Today ${clock}`;
  }
  if (sameCalendarDay(targetDay, yesterday)) {
    return `Yesterday ${clock}`;
  }
  const sameYear = targetDay.year === today.year;
  return `${formatShortDateInZone(target, !sameYear, displayTz)} · ${clock}`;
}

/** Plain-language summary of any schedule, free of cron syntax or raw ISO strings. */
export function formatPlainScheduleSummary(schedule: RoutineSchedule): string {
  if (schedule.kind === "once_exact") {
    const match = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(schedule.local_datetime);
    if (!match) return "Once";
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    const clock = formatClock12h(`${match[4]}:${match[5]}`);
    const dateObj = new Date(year, month - 1, day);
    const sameYear = year === new Date().getFullYear();
    const dateLabel = dateObj.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      ...(sameYear ? {} : { year: "numeric" }),
    });
    return `Once on ${dateLabel} at ${clock}`;
  }

  if (schedule.kind === "once_timer") {
    const seconds = schedule.duration_seconds;
    if (seconds >= 3600 && seconds % 3600 === 0) {
      const hours = seconds / 3600;
      return `Once in ${hours} ${hours === 1 ? "hour" : "hours"}`;
    }
    if (seconds >= 60 && seconds % 60 === 0) {
      const minutes = seconds / 60;
      return `Once in ${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
    }
    return `Once in ${seconds} ${seconds === 1 ? "second" : "seconds"}`;
  }

  const fuzzySuffix =
    schedule.kind === "recurring_fuzzy"
      ? ` (around ±${schedule.jitter_minutes} min)`
      : "";

  if (schedule.cadence === "interval") {
    const mins = schedule.interval_minutes ?? 60;
    const base =
      mins >= 60 && mins % 60 === 0
        ? `Every ${mins / 60} ${mins / 60 === 1 ? "hour" : "hours"}`
        : `Every ${mins} ${mins === 1 ? "minute" : "minutes"}`;
    return `${base}${fuzzySuffix}`;
  }

  const clock = schedule.time_of_day ? formatClock12h(schedule.time_of_day) : "";
  if (schedule.cadence === "daily") {
    return `Every day at ${clock}${fuzzySuffix}`;
  }
  if (schedule.cadence === "weekdays") {
    return `Weekdays at ${clock}${fuzzySuffix}`;
  }
  if (schedule.cadence === "weekly") {
    const days = (schedule.weekdays ?? [])
      .map((day) => WEEKDAY_CHIPS[day]?.short)
      .filter(Boolean)
      .join(", ");
    return `Every ${days || "week"} at ${clock}${fuzzySuffix}`;
  }
  const dayOfMonth = schedule.day_of_month ?? 1;
  return `Monthly on day ${dayOfMonth} at ${clock}${fuzzySuffix}`;
}

export interface GroupedRoutines {
  upcoming: RoutineView[];
  later: RoutineView[];
}

function compareNextRunAsc(a: RoutineView, b: RoutineView): number {
  const ta = Date.parse(a.next_run_at);
  const tb = Date.parse(b.next_run_at);
  if (Number.isFinite(ta) && Number.isFinite(tb) && ta !== tb) return ta - tb;
  return a.next_run_at.localeCompare(b.next_run_at);
}

/** Split routines into Upcoming (today/tomorrow) and Later (after tomorrow), soonest first. */
export function groupRoutinesByBucket(routines: RoutineView[]): GroupedRoutines {
  const upcoming: RoutineView[] = [];
  const later: RoutineView[] = [];
  for (const routine of routines) {
    if (routine.bucket === "later") {
      later.push(routine);
    } else {
      upcoming.push(routine);
    }
  }
  upcoming.sort(compareNextRunAsc);
  later.sort(compareNextRunAsc);
  return { upcoming, later };
}

export function matchesRoutineQuery(routine: RoutineView, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return (
    routine.title.toLowerCase().includes(needle) ||
    routine.instructions.toLowerCase().includes(needle) ||
    routine.schedule_summary.toLowerCase().includes(needle) ||
    formatPlainScheduleSummary(routine.schedule).toLowerCase().includes(needle)
  );
}

export function matchesRoutineRunQuery(run: RoutineRunSummary, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return (
    run.routine_title_snapshot.toLowerCase().includes(needle) ||
    routineSourceLabel(run.source).toLowerCase().includes(needle) ||
    routineRunStatusLabel(run.status).toLowerCase().includes(needle) ||
    (run.error?.toLowerCase().includes(needle) ?? false)
  );
}

// ── Schedule Form State & Validation ─────────────────────────────────────────

export function defaultScheduleFormState(now = new Date()): RoutineScheduleFormState {
  const tomorrow = new Date(now.getTime());
  tomorrow.setDate(tomorrow.getDate() + 1);
  tomorrow.setHours(9, 0, 0, 0);
  return {
    mode: "recurring",
    date: formatDateYmd(tomorrow),
    time: "09:00",
    timerAmount: 30,
    timerUnit: "minutes",
    cadence: "daily",
    intervalAmount: 1,
    intervalUnit: "hours",
    weekdays: [0, 1, 2, 3, 4],
    dayOfMonth: now.getDate(),
    fuzzy: false,
    jitterMinutes: DEFAULT_FUZZY_JITTER_MINUTES,
  };
}

export function scheduleToFormState(
  schedule: RoutineSchedule,
  fallbackNow = new Date(),
): RoutineScheduleFormState {
  const base = defaultScheduleFormState(fallbackNow);
  if (schedule.kind === "once_exact") {
    const match = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(schedule.local_datetime);
    return {
      ...base,
      mode: "once_exact",
      date: match ? match[1] : base.date,
      time: match ? match[2] : base.time,
    };
  }
  if (schedule.kind === "once_timer") {
    const seconds = schedule.duration_seconds;
    if (seconds >= 3600 && seconds % 3600 === 0) {
      return {
        ...base,
        mode: "once_timer",
        timerAmount: seconds / 3600,
        timerUnit: "hours",
      };
    }
    return {
      ...base,
      mode: "once_timer",
      timerAmount: Math.max(1, Math.round(seconds / 60)),
      timerUnit: "minutes",
    };
  }
  const fuzzy = schedule.kind === "recurring_fuzzy";
  const jitterMinutes = fuzzy ? schedule.jitter_minutes : DEFAULT_FUZZY_JITTER_MINUTES;
  if (schedule.cadence === "interval") {
    const mins = schedule.interval_minutes ?? 60;
    const useHours = mins >= 60 && mins % 60 === 0;
    return {
      ...base,
      mode: "recurring",
      cadence: "interval",
      intervalAmount: useHours ? mins / 60 : mins,
      intervalUnit: useHours ? "hours" : "minutes",
      fuzzy,
      jitterMinutes,
    };
  }
  return {
    ...base,
    mode: "recurring",
    cadence: schedule.cadence,
    time: schedule.time_of_day ?? formatTimeHm(fallbackNow),
    weekdays:
      schedule.cadence === "weekly" && schedule.weekdays?.length
        ? [...schedule.weekdays]
        : base.weekdays,
    dayOfMonth:
      schedule.cadence === "monthly" && schedule.day_of_month
        ? schedule.day_of_month
        : base.dayOfMonth,
    fuzzy,
    jitterMinutes,
  };
}

export interface BuildScheduleResult {
  schedule?: RoutineSchedule;
  error?: string;
}

/** Validate form inputs in plain language and build a strict backend-compatible schedule payload. */
export function buildSchedulePayload(
  form: RoutineScheduleFormState,
  hostTimezone?: string | null,
): BuildScheduleResult {
  const tz = hostTimezone?.trim() || undefined;

  if (form.mode === "once_exact") {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(form.date)) {
      return { error: "Choose a valid date." };
    }
    if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(form.time)) {
      return { error: "Choose a valid time." };
    }
    const schedule: OnceExactSchedule = {
      kind: "once_exact",
      local_datetime: `${form.date}T${form.time}`,
      ...(tz ? { timezone: tz } : {}),
    };
    return { schedule };
  }

  if (form.mode === "once_timer") {
    if (!Number.isInteger(form.timerAmount) || form.timerAmount < 1) {
      return { error: "Enter a whole number of minutes or hours for the timer." };
    }
    const durationSeconds =
      form.timerUnit === "hours" ? form.timerAmount * 3600 : form.timerAmount * 60;
    if (durationSeconds < 1 || durationSeconds > MAX_TIMER_SECONDS) {
      return { error: "Timers can be set up to one year from now." };
    }
    const schedule: OnceTimerSchedule = {
      kind: "once_timer",
      duration_seconds: durationSeconds,
    };
    return { schedule };
  }

  if (form.fuzzy) {
    if (
      !Number.isInteger(form.jitterMinutes) ||
      form.jitterMinutes < 1 ||
      form.jitterMinutes > MAX_JITTER_MINUTES
    ) {
      return { error: "The around-this-time window must be between 1 and 180 minutes." };
    }
  }

  if (form.cadence === "interval") {
    if (!Number.isInteger(form.intervalAmount) || form.intervalAmount < 1) {
      return { error: "Enter how often this routine should repeat." };
    }
    const intervalMinutes =
      form.intervalUnit === "hours" ? form.intervalAmount * 60 : form.intervalAmount;
    if (intervalMinutes < 1 || intervalMinutes > MAX_INTERVAL_MINUTES) {
      return { error: "Repeating intervals can be between 1 minute and 30 days." };
    }
    if (form.fuzzy) {
      const schedule: RecurringFuzzySchedule = {
        kind: "recurring_fuzzy",
        cadence: "interval",
        interval_minutes: intervalMinutes,
        jitter_minutes: form.jitterMinutes,
      };
      return { schedule };
    }
    const schedule: RecurringFixedSchedule = {
      kind: "recurring_fixed",
      cadence: "interval",
      interval_minutes: intervalMinutes,
    };
    return { schedule };
  }

  if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(form.time)) {
    return { error: "Choose what time of day this routine should run." };
  }

  if (form.cadence === "weekly") {
    const weekdays = Array.from(new Set(form.weekdays))
      .filter((d) => Number.isInteger(d) && d >= 0 && d <= 6)
      .sort((a, b) => a - b);
    if (weekdays.length === 0) {
      return { error: "Pick at least one day of the week." };
    }
    if (form.fuzzy) {
      const schedule: RecurringFuzzySchedule = {
        kind: "recurring_fuzzy",
        cadence: "weekly",
        time_of_day: form.time,
        weekdays,
        jitter_minutes: form.jitterMinutes,
        ...(tz ? { timezone: tz } : {}),
      };
      return { schedule };
    }
    const schedule: RecurringFixedSchedule = {
      kind: "recurring_fixed",
      cadence: "weekly",
      time_of_day: form.time,
      weekdays,
      ...(tz ? { timezone: tz } : {}),
    };
    return { schedule };
  }

  if (form.cadence === "monthly") {
    if (!Number.isInteger(form.dayOfMonth) || form.dayOfMonth < 1 || form.dayOfMonth > 31) {
      return { error: "Pick a day of the month between 1 and 31." };
    }
    if (form.fuzzy) {
      const schedule: RecurringFuzzySchedule = {
        kind: "recurring_fuzzy",
        cadence: "monthly",
        time_of_day: form.time,
        day_of_month: form.dayOfMonth,
        jitter_minutes: form.jitterMinutes,
        ...(tz ? { timezone: tz } : {}),
      };
      return { schedule };
    }
    const schedule: RecurringFixedSchedule = {
      kind: "recurring_fixed",
      cadence: "monthly",
      time_of_day: form.time,
      day_of_month: form.dayOfMonth,
      ...(tz ? { timezone: tz } : {}),
    };
    return { schedule };
  }

  // Daily or weekdays
  if (form.fuzzy) {
    const schedule: RecurringFuzzySchedule = {
      kind: "recurring_fuzzy",
      cadence: form.cadence,
      time_of_day: form.time,
      jitter_minutes: form.jitterMinutes,
      ...(tz ? { timezone: tz } : {}),
    };
    return { schedule };
  }
  const schedule: RecurringFixedSchedule = {
    kind: "recurring_fixed",
    cadence: form.cadence,
    time_of_day: form.time,
    ...(tz ? { timezone: tz } : {}),
  };
  return { schedule };
}

export interface SettledRunsState {
  items: RoutineRunSummary[];
  total: number;
  hasMore: boolean;
  nextCursor: string | null;
  loadedExtraPages: boolean;
}

export const EMPTY_SETTLED_RUNS: SettledRunsState = {
  items: [],
  total: 0,
  hasMore: false,
  nextCursor: null,
  loadedExtraPages: false,
};

/**
 * Merge a freshly fetched page-1 Settled response with any previously loaded
 * older pages so background refreshes preserve runs loaded via "Show more".
 */
export function mergeSettledRunsRefresh(
  previous: SettledRunsState,
  freshPageOne: RoutineRunListResponse,
  reset = false,
): SettledRunsState {
  if (reset || !previous.loadedExtraPages) {
    return {
      items: freshPageOne.items,
      total: freshPageOne.total,
      hasMore: freshPageOne.has_more,
      nextCursor: freshPageOne.next_cursor,
      loadedExtraPages: false,
    };
  }
  const freshIds = new Set(freshPageOne.items.map((item) => item.id));
  const preservedTail = previous.items.filter((item) => !freshIds.has(item.id));
  const merged = [...freshPageOne.items, ...preservedTail];
  return {
    items: merged,
    total: Math.max(freshPageOne.total, merged.length),
    hasMore: previous.hasMore,
    nextCursor: previous.nextCursor,
    loadedExtraPages: preservedTail.length > 0,
  };
}

/** Append a cursor-fetched page of older Settled runs while keeping pagination state. */
export function appendSettledRunsPage(
  previous: SettledRunsState,
  nextPage: RoutineRunListResponse,
): SettledRunsState {
  const seen = new Set(previous.items.map((item) => item.id));
  const additions = nextPage.items.filter((item) => !seen.has(item.id));
  const merged = [...previous.items, ...additions];
  return {
    items: merged,
    total: Math.max(nextPage.total, merged.length),
    hasMore: nextPage.has_more,
    nextCursor: nextPage.next_cursor,
    loadedExtraPages: true,
  };
}

// ── Living Pet Heartbeat Mood Priority ───────────────────────────────────────

export interface ChatPetMoodInput {
  statusLoaded: boolean;
  modelLoading: boolean;
  typing: boolean;
  generating?: boolean;
  imagePending?: boolean;
  chatReady: boolean;
  hasDraft: boolean;
  heartbeatPulsing: boolean;
}

/**
 * Determine the resting pet animation state in Chat.
 * Active interactive chat work and user drafting take priority over a subtle
 * idle Heartbeat thinking pulse; when idle and pulsing, the pet enters "waiting".
 */
export function resolveChatPetRestingMood(input: ChatPetMoodInput): PetState {
  if (!input.statusLoaded) return "idle";
  if (input.modelLoading) return "waiting";
  if (input.typing) return "running";
  if (input.generating || input.imagePending) return "waiting";
  if (!input.chatReady) return "waiting";
  if (input.hasDraft) return "review";
  if (input.heartbeatPulsing) return "waiting";
  return "idle";
}
