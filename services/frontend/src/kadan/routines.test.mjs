import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

function loadTs(filename, mocks) {
  const source = ts.transpileModule(
    readFileSync(new URL(filename, import.meta.url), "utf8"),
    {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
      },
    },
  ).outputText;
  const exports = {};
  runInNewContext(source, {
    exports,
    require: name => {
      assert.ok(name in mocks, `Unexpected require(${name}) in ${filename}`);
      return mocks[name];
    },
    URLSearchParams,
    setTimeout: () => 0,
    clearTimeout() {},
  });
  return exports;
}

const plain = value => JSON.parse(JSON.stringify(value));

function createApiRecorder() {
  const calls = [];
  const nextResponses = [];
  return {
    calls,
    queue(value) {
      nextResponses.push(value);
    },
    module: {
      ApiError: class ApiError extends Error {
        constructor(message, status, code) {
          super(message);
          this.status = status;
          this.code = code;
        }
      },
      agentPath: key => `/agents/${encodeURIComponent(key)}`,
      async api(path, body, method) {
        calls.push({ path, body, method });
        const next = nextResponses.shift();
        if (next instanceof Error) throw next;
        return next;
      },
    },
  };
}

function elements(node) {
  if (!node || typeof node !== "object") return [];
  if (typeof node.type === "function") return elements(node.type(node.props ?? {}));
  return [node, ...[node.props?.children].flat(Infinity).flatMap(child => elements(child ?? null))];
}

function textOf(node) {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (!node || typeof node !== "object") return "";
  if (typeof node.type === "function") return textOf(node.type(node.props ?? {}));
  return [node.props?.children].flat(Infinity).map(textOf).join("");
}

const recorder = createApiRecorder();
const routines = loadTs("./routines.ts", { "./api": recorder.module });

// ── Schedule Payload Construction & Round-trips ──────────────────────────────

test("buildSchedulePayload builds once_exact, once_timer, recurring_fixed, and recurring_fuzzy without forbidden extra fields", () => {
  const base = routines.defaultScheduleFormState(new Date("2026-11-29T12:00:00Z"));

  const exact = routines.buildSchedulePayload(
    { ...base, mode: "once_exact", date: "2026-12-01", time: "20:00" },
    "America/New_York",
  );
  assert.deepEqual(plain(exact.schedule), {
    kind: "once_exact",
    local_datetime: "2026-12-01T20:00",
    timezone: "America/New_York",
  });

  const timerMin = routines.buildSchedulePayload({
    ...base,
    mode: "once_timer",
    timerAmount: 45,
    timerUnit: "minutes",
  });
  assert.deepEqual(plain(timerMin.schedule), {
    kind: "once_timer",
    duration_seconds: 2700,
  });

  const timerHr = routines.buildSchedulePayload({
    ...base,
    mode: "once_timer",
    timerAmount: 2,
    timerUnit: "hours",
  });
  assert.deepEqual(plain(timerHr.schedule), {
    kind: "once_timer",
    duration_seconds: 7200,
  });

  const fixedDaily = routines.buildSchedulePayload(
    { ...base, mode: "recurring", cadence: "daily", time: "08:00", fuzzy: false },
    "America/New_York",
  );
  assert.deepEqual(plain(fixedDaily.schedule), {
    kind: "recurring_fixed",
    cadence: "daily",
    time_of_day: "08:00",
    timezone: "America/New_York",
  });
  assert.equal("interval_minutes" in fixedDaily.schedule, false);
  assert.equal("weekdays" in fixedDaily.schedule, false);

  const fuzzyWeeklyDefault = routines.buildSchedulePayload(
    {
      ...base,
      mode: "recurring",
      cadence: "weekly",
      time: "09:30",
      weekdays: [4, 0, 2, 0],
      fuzzy: true,
      jitterMinutes: routines.DEFAULT_FUZZY_JITTER_MINUTES,
    },
    "America/New_York",
  );
  assert.deepEqual(plain(fuzzyWeeklyDefault.schedule), {
    kind: "recurring_fuzzy",
    cadence: "weekly",
    time_of_day: "09:30",
    weekdays: [0, 2, 4],
    jitter_minutes: 10,
    timezone: "America/New_York",
  });

  const fuzzyIntervalCustom = routines.buildSchedulePayload(
    {
      ...base,
      mode: "recurring",
      cadence: "interval",
      intervalAmount: 3,
      intervalUnit: "hours",
      fuzzy: true,
      jitterMinutes: 25,
    },
    "America/New_York",
  );
  assert.deepEqual(plain(fuzzyIntervalCustom.schedule), {
    kind: "recurring_fuzzy",
    cadence: "interval",
    interval_minutes: 180,
    jitter_minutes: 25,
  });
  assert.equal("timezone" in fuzzyIntervalCustom.schedule, false);
  assert.equal("time_of_day" in fuzzyIntervalCustom.schedule, false);

  const monthly = routines.buildSchedulePayload(
    { ...base, mode: "recurring", cadence: "monthly", dayOfMonth: 15, time: "10:00", fuzzy: false },
    "UTC",
  );
  assert.deepEqual(plain(monthly.schedule), {
    kind: "recurring_fixed",
    cadence: "monthly",
    day_of_month: 15,
    time_of_day: "10:00",
    timezone: "UTC",
  });
});

test("buildSchedulePayload rejects invalid inputs with plain-language messages and round-trips via scheduleToFormState", () => {
  const base = routines.defaultScheduleFormState();
  assert.match(
    routines.buildSchedulePayload({ ...base, mode: "recurring", cadence: "weekly", weekdays: [] }).error,
    /day of the week/i,
  );
  assert.match(
    routines.buildSchedulePayload({ ...base, mode: "recurring", fuzzy: true, jitterMinutes: 240 }).error,
    /1 and 180 minutes/i,
  );
  assert.match(
    routines.buildSchedulePayload({ ...base, mode: "once_timer", timerAmount: 0 }).error,
    /whole number/i,
  );

  const fuzzy = {
    kind: "recurring_fuzzy",
    cadence: "weekly",
    time_of_day: "07:45",
    weekdays: [1, 3],
    jitter_minutes: 15,
    timezone: "UTC",
  };
  const parsed = routines.scheduleToFormState(fuzzy);
  assert.equal(parsed.mode, "recurring");
  assert.equal(parsed.cadence, "weekly");
  assert.equal(parsed.time, "07:45");
  assert.deepEqual(plain(parsed.weekdays), [1, 3]);
  assert.equal(parsed.fuzzy, true);
  assert.equal(parsed.jitterMinutes, 15);
});

// ── Plain-language Time Formatting, Grouping & Search ────────────────────────

test("formatRoutineNextRun produces plain-language relative and local labels without jargon", () => {
  const now = Date.parse("2026-11-29T18:00:00Z"); // 1:00 PM EST
  const schedule = { kind: "recurring_fixed", cadence: "daily", time_of_day: "20:00", timezone: "America/New_York" };

  assert.equal(
    routines.formatRoutineNextRun({ next_run_at: "2026-11-29T18:42:00Z", schedule }, "America/New_York", now),
    "In 42 min",
  );
  assert.equal(
    routines.formatRoutineNextRun({ next_run_at: "2026-11-30T01:00:00Z", schedule }, "America/New_York", now),
    "Today 8:00 PM",
  );
  assert.equal(
    routines.formatRoutineNextRun({ next_run_at: "2026-11-30T13:00:00Z", schedule }, "America/New_York", now),
    "Tomorrow 8:00 AM",
  );
  const later = routines.formatRoutineNextRun(
    { next_run_at: "2026-12-04T14:30:00Z", schedule },
    "America/New_York",
    now,
  );
  assert.match(later, /Dec 4/);
  assert.match(later, /9:30 AM/);
});

test("formatPlainScheduleSummary formats schedules in plain language with zero cron syntax", () => {
  assert.equal(
    routines.formatPlainScheduleSummary({ kind: "once_timer", duration_seconds: 1800 }),
    "Once in 30 minutes",
  );
  assert.equal(
    routines.formatPlainScheduleSummary({ kind: "recurring_fixed", cadence: "weekdays", time_of_day: "09:00" }),
    "Weekdays at 9:00 AM",
  );
  assert.equal(
    routines.formatPlainScheduleSummary({
      kind: "recurring_fuzzy",
      cadence: "daily",
      time_of_day: "08:00",
      jitter_minutes: 10,
    }),
    "Every day at 8:00 AM (around ±10 min)",
  );
  assert.equal(
    routines.formatPlainScheduleSummary({
      kind: "recurring_fixed",
      cadence: "weekly",
      time_of_day: "14:15",
      weekdays: [0, 4],
    }),
    "Every Mon, Fri at 2:15 PM",
  );
});

test("groupRoutinesByBucket splits upcoming vs later sorted soonest first, and search filters routines and runs", () => {
  const list = [
    {
      id: "later-2",
      title: "Quarter close",
      instructions: "Prepare quarterly report.",
      schedule: { kind: "recurring_fixed", cadence: "monthly", day_of_month: 28, time_of_day: "09:00" },
      schedule_summary: "Monthly (day 28) at 9:00 AM",
      bucket: "later",
      next_run_at: "2026-12-28T14:00:00Z",
    },
    {
      id: "up-2",
      title: "Evening digest",
      instructions: "Summarize today's updates.",
      schedule: { kind: "recurring_fixed", cadence: "daily", time_of_day: "20:00" },
      schedule_summary: "Daily at 8:00 PM",
      bucket: "upcoming",
      next_run_at: "2026-11-30T01:00:00Z",
    },
    {
      id: "up-1",
      title: "Afternoon timer",
      instructions: "Remind me about laundry.",
      schedule: { kind: "once_timer", duration_seconds: 1200 },
      schedule_summary: "Timer (20 minutes)",
      bucket: "upcoming",
      next_run_at: "2026-11-29T19:20:00Z",
    },
    {
      id: "later-1",
      title: "Weekly standup prep",
      instructions: "Draft notes for Monday standup.",
      schedule: { kind: "recurring_fixed", cadence: "weekly", weekdays: [0], time_of_day: "08:30" },
      schedule_summary: "Weekly (Monday) at 8:30 AM",
      bucket: "later",
      next_run_at: "2026-12-07T13:30:00Z",
    },
  ];
  const grouped = routines.groupRoutinesByBucket(list);
  assert.deepEqual(plain(grouped.upcoming.map(r => r.id)), ["up-1", "up-2"]);
  assert.deepEqual(plain(grouped.later.map(r => r.id)), ["later-1", "later-2"]);

  assert.equal(routines.matchesRoutineQuery(list[2], "laundry"), true);
  assert.equal(routines.matchesRoutineQuery(list[2], "quarterly"), false);

  const run = {
    id: "run-1",
    source: "heartbeat",
    routine_title_snapshot: "Heartbeat check",
    status: "failed",
    error: "Local service timed out.",
  };
  assert.equal(routines.matchesRoutineRunQuery(run, "heartbeat"), true);
  assert.equal(routines.matchesRoutineRunQuery(run, "failed"), true);
  assert.equal(routines.matchesRoutineRunQuery(run, "timed out"), true);
  assert.equal(routines.matchesRoutineRunQuery(run, "unrelated"), false);
});

// ── API Endpoints & Methods ──────────────────────────────────────────────────

test("routines API functions target exact Kadan backend routes", async () => {
  recorder.calls.length = 0;
  recorder.queue({ host_timezone: "UTC", items: [] });
  await routines.listRoutines("mi", "morning");
  recorder.queue({ id: "r1" });
  await routines.createRoutine("mi", {
    title: "Morning",
    instructions: "Say hi",
    schedule: { kind: "once_timer", duration_seconds: 60 },
    only_when_idle: true,
  });
  recorder.queue({ routine: { id: "r1" }, host_timezone: "UTC", recent_runs: [] });
  await routines.getRoutine("mi", "r1");
  recorder.queue({ id: "r1" });
  await routines.updateRoutine("mi", "r1", { title: "Updated", expected_version: 1 });
  recorder.queue(undefined);
  await routines.cancelRoutine("mi", "r1", 2);
  recorder.queue({ items: [], total: 0, has_more: false, next_cursor: null, unread_failed_count: 0 });
  await routines.listRoutineRuns("mi", { bucket: "settled", limit: 25, cursor: "abc" });
  recorder.queue({ id: "run1" });
  await routines.getRoutineRun("mi", "run1");
  recorder.queue({ id: "run1", status: "cancelled" });
  await routines.stopRoutineRun("mi", "run1");
  recorder.queue({ run: { id: "run1" }, unread_failed_count: 0 });
  await routines.acknowledgeRoutineRun("mi", "run1");
  recorder.queue({ agent_key: "mi", pulsing: true });
  await routines.getHeartbeatState("mi");

  assert.deepEqual(
    recorder.calls.map(c => [c.method ?? "GET", c.path]),
    [
      ["GET", "/agents/mi/routines?q=morning"],
      ["POST", "/agents/mi/routines"],
      ["GET", "/agents/mi/routines/r1"],
      ["PUT", "/agents/mi/routines/r1"],
      ["DELETE", "/agents/mi/routines/r1?expected_version=2"],
      ["GET", "/agents/mi/routine-runs?bucket=settled&limit=25&cursor=abc"],
      ["GET", "/agents/mi/routine-runs/run1"],
      ["POST", "/agents/mi/routine-runs/run1/stop"],
      ["POST", "/agents/mi/routine-runs/run1/acknowledge"],
      ["GET", "/agents/mi/heartbeat"],
    ],
  );
});

// ── Pet Heartbeat Thinking Mood Priority ─────────────────────────────────────

test("resolveChatPetRestingMood pulses waiting when idle, and yields to active chat work or drafting", () => {
  assert.equal(
    routines.resolveChatPetRestingMood({
      statusLoaded: true,
      modelLoading: false,
      typing: false,
      generating: false,
      imagePending: false,
      chatReady: true,
      hasDraft: false,
      heartbeatPulsing: true,
    }),
    "waiting",
  );
  assert.equal(
    routines.resolveChatPetRestingMood({
      statusLoaded: true,
      modelLoading: false,
      typing: false,
      generating: false,
      imagePending: false,
      chatReady: true,
      hasDraft: false,
      heartbeatPulsing: false,
    }),
    "idle",
  );
  // Active interactive chat typing takes priority over heartbeat pulse.
  assert.equal(
    routines.resolveChatPetRestingMood({
      statusLoaded: true,
      modelLoading: false,
      typing: true,
      generating: true,
      imagePending: false,
      chatReady: true,
      hasDraft: false,
      heartbeatPulsing: true,
    }),
    "running",
  );
  // Drafting takes priority over heartbeat pulse.
  assert.equal(
    routines.resolveChatPetRestingMood({
      statusLoaded: true,
      modelLoading: false,
      typing: false,
      generating: false,
      imagePending: false,
      chatReady: true,
      hasDraft: true,
      heartbeatPulsing: true,
    }),
    "review",
  );
});

// ── RoutineDetailView & RoutineRunView Unit Tests ────────────────────────────

test("RoutineDetailView renders schedule, instructions, recent runs, Edit and Cancel routine (no Pause button)", async () => {
  const jsx = (type, props) => ({ type, props });
  const slots = [];
  const effects = [];
  let cursor = 0;

  const routineDetail = {
    routine: {
      id: "r1",
      agent_key: "mi",
      title: "Morning digest",
      instructions: "Check my reminders and summarize.",
      schedule: { kind: "recurring_fuzzy", cadence: "daily", time_of_day: "08:00", jitter_minutes: 10 },
      schedule_summary: "Daily at 8:00 AM (±10m)",
      only_when_idle: true,
      next_run_at: new Date(Date.now() + 30 * 60_000).toISOString(),
      next_run_local: "2026-11-29T14:30:00-05:00",
      bucket: "upcoming",
      last_run_at: null,
      version: 3,
      created_at: "2026-11-29T10:00:00Z",
      updated_at: "2026-11-29T10:00:00Z",
    },
    host_timezone: "America/New_York",
    recent_runs: [
      {
        id: "run-9",
        source: "routine",
        routine_id: "r1",
        routine_title_snapshot: "Morning digest",
        trigger_reason: "scheduled",
        scheduled_for: "2026-11-28T13:00:00Z",
        status: "completed",
        error: null,
        error_seen_at: null,
        posted_to_primary_chat: true,
        primary_chat_message_ids: ["m1"],
        started_at: "2026-11-28T13:00:00Z",
        finished_at: "2026-11-28T13:00:45Z",
        created_at: "2026-11-28T13:00:00Z",
        updated_at: "2026-11-28T13:00:45Z",
      },
    ],
  };

  const apiMocks = {
    ...routines,
    getRoutine: async () => routineDetail,
  };

  const RoutineDetailView = loadTs("./RoutineDetailView.tsx", {
    react: {
      useCallback: fn => fn,
      useEffect: (fn, deps) => {
        const i = cursor++;
        const prev = slots[i];
        if (!prev || deps.some((v, idx) => v !== prev[idx])) {
          slots[i] = deps;
          effects.push(fn);
        }
      },
      useState: initial => {
        const i = cursor++;
        if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
        return [slots[i], val => { slots[i] = typeof val === "function" ? val(slots[i]) : val; }];
      },
    },
    "react/jsx-runtime": { jsx, jsxs: jsx, Fragment: "Fragment" },
    "lucide-react": new Proxy({}, { get: (_, name) => String(name) }),
    "./api": recorder.module,
    "./ConfirmDialog": { default: "ConfirmDialog" },
    "./RoutineForm": { default: "RoutineForm" },
    "./routines": apiMocks,
  }).default;

  const openedRuns = [];
  const render = () => {
    cursor = 0;
    const tree = RoutineDetailView({
      agentKey: "mi",
      routineId: "r1",
      onOpenRun: id => openedRuns.push(id),
      onChanged() {},
      onCancelled() {},
    });
    effects.splice(0).forEach(fn => fn());
    return tree;
  };

  render();
  await new Promise(resolve => setImmediate(resolve));
  const tree = render();
  const text = textOf(tree);
  assert.ok(text.includes("Morning digest"));
  assert.ok(text.includes("Check my reminders and summarize."));
  assert.ok(text.includes("Every day at 8:00 AM (around ±10 min)"));
  assert.ok(text.includes("Only when idle"));
  assert.ok(text.includes("Edit"));
  assert.ok(text.includes("Cancel routine"));
  assert.equal(text.includes("Pause"), false, "Routines must never expose a Pause button");

  const runRow = elements(tree).find(n => n.props?.className?.includes?.("routine-history-row"));
  runRow.props.onClick();
  assert.deepEqual(openedRuns, ["run-9"]);
});

test("RoutineRunView renders audit transcript, View in chat, routine link, and auto-acknowledges unread failed runs", async () => {
  const jsx = (type, props) => ({ type, props });
  const slots = [];
  const effects = [];
  let cursor = 0;
  const acked = [];
  const openedRoutines = [];
  let openedChat = 0;

  const failedRun = {
    id: "run-fail-1",
    source: "routine",
    routine_id: "r1",
    routine_exists: true,
    routine_title_snapshot: "Morning digest",
    trigger_reason: "scheduled",
    scheduled_for: "2026-11-29T13:00:00Z",
    instructions_snapshot: "Check notes and send summary.",
    status: "failed",
    error: "This run couldn't finish because a local Kadan service was unavailable or timed out.",
    error_details: "ConnectionError: upstream timeout",
    error_seen_at: null,
    posted_to_primary_chat: true,
    primary_chat_message_ids: ["m1"],
    started_at: "2026-11-29T13:00:00Z",
    finished_at: "2026-11-29T13:01:00Z",
    created_at: "2026-11-29T13:00:00Z",
    updated_at: "2026-11-29T13:01:00Z",
    transcript: [
      {
        kind: "assistant",
        created_at: "2026-11-29T13:00:10Z",
        content: "Checking your reminders now.",
        attachment_ids: [],
        call_id: null,
        tool: null,
        arguments: null,
        name: null,
        data: null,
      },
      {
        kind: "tool_call",
        created_at: "2026-11-29T13:00:12Z",
        content: null,
        attachment_ids: [],
        call_id: "c1",
        tool: "read_memory",
        arguments: { query: "reminders" },
        name: null,
        data: null,
      },
      {
        kind: "tool_result",
        created_at: "2026-11-29T13:00:14Z",
        content: null,
        attachment_ids: [],
        call_id: "c1",
        tool: "read_memory",
        arguments: null,
        name: null,
        data: { ok: false, error: "timed out" },
      },
    ],
    events: [
      {
        id: "ev1",
        kind: "work",
        content: "Background check completed.",
        created_at: "2026-11-29T13:00:30Z",
        consumed_at: "2026-11-29T13:00:31Z",
      },
    ],
  };

  const apiMocks = {
    ...routines,
    getRoutineRun: async () => failedRun,
    acknowledgeRoutineRun: async (_key, id) => {
      acked.push(id);
      return { run: { ...failedRun, error_seen_at: "2026-11-29T13:05:00Z" }, unread_failed_count: 0 };
    },
  };

  const RoutineRunView = loadTs("./RoutineRunView.tsx", {
    react: {
      useEffect: fn => effects.push(fn),
      useRef: initial => {
        const i = cursor++;
        return slots[i] ??= { current: initial };
      },
      useState: initial => {
        const i = cursor++;
        if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
        return [slots[i], val => { slots[i] = typeof val === "function" ? val(slots[i]) : val; }];
      },
    },
    "react/jsx-runtime": { jsx, jsxs: jsx, Fragment: "Fragment" },
    "lucide-react": new Proxy({}, { get: (_, name) => String(name) }),
    "./Markdown": { default: "Markdown" },
    "./routines": apiMocks,
  }).default;

  const acknowledgedEvents = [];
  const render = () => {
    cursor = 0;
    const tree = RoutineRunView({
      agentKey: "mi",
      runId: "run-fail-1",
      hostTimezone: "America/New_York",
      onOpenRoutine: id => openedRoutines.push(id),
      onOpenChat: () => { openedChat++; },
      onChanged() {},
      onAcknowledged: (run, count) => acknowledgedEvents.push({ id: run.id, count }),
    });
    effects.splice(0).forEach(fn => fn());
    return tree;
  };

  render();
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  const tree = render();
  const nodes = elements(tree);
  const text = textOf(tree);

  assert.deepEqual(acked, ["run-fail-1"]);
  assert.deepEqual(acknowledgedEvents, [{ id: "run-fail-1", count: 0 }]);
  assert.ok(text.includes("Morning digest"));
  assert.ok(text.includes("Failed"));
  assert.ok(text.includes("View in chat"));
  assert.ok(text.includes("Scheduled routine"));
  assert.ok(text.includes("Used Read memory"));
  assert.ok(text.includes("Read memory ran into a problem"));
  assert.ok(text.includes("Background check completed."));

  nodes.find(n => n.props?.className === "routine-source-link").props.onClick();
  assert.deepEqual(openedRoutines, ["r1"]);
  nodes.find(n => n.type === "button" && textOf(n).includes("View in chat")).props.onClick();
  assert.equal(openedChat, 1);
});

test("RoutineForm submits plain-language recurring_fuzzy schedule with optional title and only_when_idle", async () => {
  const jsx = (type, props) => ({ type, props });
  const slots = [];
  let cursor = 0;
  const submitted = [];

  const RoutineForm = loadTs("./RoutineForm.tsx", {
    react: {
      useState: initial => {
        const i = cursor++;
        if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
        return [slots[i], val => { slots[i] = typeof val === "function" ? val(slots[i]) : val; }];
      },
    },
    "react/jsx-runtime": { jsx, jsxs: jsx, Fragment: "Fragment" },
    "lucide-react": new Proxy({}, { get: (_, name) => String(name) }),
    "./routines": routines,
  }).default;

  const render = () => {
    cursor = 0;
    return RoutineForm({
      hostTimezone: "America/New_York",
      submitLabel: "Create routine",
      onSubmit: payload => { submitted.push(plain(payload)); },
    });
  };

  let tree = render();
  const findTextarea = root => elements(root).find(n => n.type === "textarea");
  findTextarea(tree).props.onChange({ target: { value: "Summarize my day every evening" } });
  tree = render();

  // Enable "Around this time" fuzzy checkbox (first checkbox) and "Only run when nothing else is busy" (second).
  const checkboxes = elements(tree).filter(n => n.type === "input" && n.props?.type === "checkbox");
  assert.equal(checkboxes.length, 2);
  checkboxes[0].props.onChange({ target: { checked: true } });
  checkboxes[1].props.onChange({ target: { checked: true } });
  tree = render();

  assert.ok(textOf(tree).includes("±10 min"));
  const form = elements(tree).find(n => n.type === "form");
  await form.props.onSubmit({ preventDefault() {} });

  assert.equal(submitted.length, 1);
  assert.deepEqual(submitted[0], {
    title: null,
    instructions: "Summarize my day every evening",
    schedule: {
      kind: "recurring_fuzzy",
      cadence: "daily",
      time_of_day: "09:00",
      jitter_minutes: 10,
      timezone: "America/New_York",
    },
    only_when_idle: true,
  });
});

test("RoutineDetailView shows a plain-language reload prompt on 409 version conflict", async () => {
  const jsx = (type, props) => ({ type, props });
  const slots = [];
  const effects = [];
  let cursor = 0;
  let loads = 0;

  const baseDetail = {
    routine: {
      id: "r1",
      agent_key: "mi",
      title: "Evening summary",
      instructions: "Summarize today.",
      schedule: { kind: "recurring_fixed", cadence: "daily", time_of_day: "20:00" },
      schedule_summary: "Daily at 8:00 PM",
      only_when_idle: false,
      next_run_at: new Date(Date.now() + 3600_000).toISOString(),
      next_run_local: "2026-11-29T20:00:00-05:00",
      bucket: "upcoming",
      last_run_at: null,
      version: 2,
      created_at: "2026-11-29T10:00:00Z",
      updated_at: "2026-11-29T10:00:00Z",
    },
    host_timezone: "America/New_York",
    recent_runs: [],
  };

  const apiMocks = {
    ...routines,
    getRoutine: async () => {
      loads++;
      return { ...baseDetail, routine: { ...baseDetail.routine, version: baseDetail.routine.version + loads - 1 } };
    },
    updateRoutine: async () => {
      throw new recorder.module.ApiError("Conflict", 409, "version_conflict");
    },
  };

  const RoutineDetailView = loadTs("./RoutineDetailView.tsx", {
    react: {
      useCallback: fn => fn,
      useEffect: (fn, deps) => {
        const i = cursor++;
        const prev = slots[i];
        if (!prev || deps.some((v, idx) => v !== prev[idx])) {
          slots[i] = deps;
          effects.push(fn);
        }
      },
      useState: initial => {
        const i = cursor++;
        if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
        return [slots[i], val => { slots[i] = typeof val === "function" ? val(slots[i]) : val; }];
      },
    },
    "react/jsx-runtime": { jsx, jsxs: jsx, Fragment: "Fragment" },
    "lucide-react": new Proxy({}, { get: (_, name) => String(name) }),
    "./api": recorder.module,
    "./ConfirmDialog": { default: "ConfirmDialog" },
    "./RoutineForm": { default: "RoutineForm" },
    "./routines": apiMocks,
  }).default;

  const render = () => {
    cursor = 0;
    const tree = RoutineDetailView({
      agentKey: "mi",
      routineId: "r1",
      onOpenRun() {},
      onChanged() {},
      onCancelled() {},
    });
    effects.splice(0).forEach(fn => fn());
    return tree;
  };

  render();
  await new Promise(resolve => setImmediate(resolve));
  let tree = render();
  elements(tree).find(n => n.type === "button" && textOf(n).includes("Edit")).props.onClick();
  tree = render();

  const formEl = elements(tree).find(n => n.type === "RoutineForm");
  await formEl.props.onSubmit({
    title: "Evening summary",
    instructions: "Summarize today carefully.",
    schedule: baseDetail.routine.schedule,
    only_when_idle: false,
  });
  tree = render();

  const text = textOf(tree);
  assert.ok(text.includes("updated somewhere else"));
  const reloadBtn = elements(tree).find(n => n.type === "button" && textOf(n).includes("Reload routine"));
  assert.ok(reloadBtn);
  reloadBtn.props.onClick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(loads, 2);
});
