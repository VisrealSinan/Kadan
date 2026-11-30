import { useEffect, useState } from "react";
import {
  AlarmClockOff,
  AlertCircle,
  Archive,
  ArchiveRestore,
  ChevronDown,
  HeartPulse,
  LayoutGrid,
  Loader2,
  Puzzle,
  RefreshCw,
  Repeat,
  Search,
  Settings,
  SquarePen,
  X,
} from "lucide-react";
import type { GroupChatSummary, NavPreviews } from "./community";
import { isParticipantActive, type GroupChatDirectChat } from "./groupChat";
import Pet from "./Pet.tsx";
import { NavTile, SpaceItemTile } from "./NavTile";
import { ParticipantAvatar, UserAvatar } from "./PetAvatar";
import PluginIcon from "./PluginIcon";
import type { UserProfile } from "./profile";
import { useAgentPet } from "./PetContext";
import ProviderIcon from "./ProviderIcon";
import {
  formatPlainScheduleSummary,
  formatRoutineNextRun,
  formatRunTimestamp,
  groupRoutinesByBucket,
  isFuzzySchedule,
  isRecurringSchedule,
  matchesRoutineQuery,
  matchesRoutineRunQuery,
  routineRunStatusLabel,
  type RoutineRunSummary,
  type RoutineView,
} from "./routines";
import type { Agent, Status } from "./types";
import {
  groupThreadsByBucket,
  isThreadActive,
  listWorkProjects,
  matchesThreadQuery,
  pendingRequestsFor,
  projectHue,
  projectInitials,
  relativeTime,
  snoozeRemaining,
  workStatusLabel,
  type WorkProject,
  type WorkThread,
} from "./work";

export type SidebarMode = "threads" | "routines";

export type Page =
  | { name: "chat" }
  | { name: "group-chat"; openDrawer?: boolean }
  | { name: "direct"; participantId: string }
  | { name: "space" }
  | { name: "plugins" }
  | { name: "settings"; section?: "remote-access"; returnToGroupChat?: boolean }
  | { name: "work-new"; mode?: "work" | "routine" }
  | { name: "work-thread"; threadId: string }
  | { name: "routine"; routineId: string }
  | { name: "routine-run"; runId: string };

type Shelf = "working" | "snoozed" | "settled";
type Shelves = Record<Shelf, boolean>;

type RoutineShelf = "running" | "settled";
type RoutineShelves = Record<RoutineShelf, boolean>;

const SHELVES_KEY = "kadan:work:shelves";
const ROUTINE_SHELVES_KEY = "kadan:routines:shelves";
const SETTLED_PAGE = 25;
const DEFAULT_SHELVES: Shelves = { working: true, snoozed: false, settled: false };
const DEFAULT_ROUTINE_SHELVES: RoutineShelves = { running: true, settled: false };

function readShelves(): Shelves {
  try {
    const raw = typeof localStorage !== "undefined" ? localStorage.getItem(SHELVES_KEY) : null;
    return raw ? { ...DEFAULT_SHELVES, ...JSON.parse(raw) } : DEFAULT_SHELVES;
  } catch {
    return DEFAULT_SHELVES;
  }
}

function writeShelves(shelves: Shelves): void {
  try {
    localStorage.setItem(SHELVES_KEY, JSON.stringify(shelves));
  } catch {
    // Shelf state is a convenience; ignore storage errors.
  }
}

function readRoutineShelves(): RoutineShelves {
  try {
    const raw =
      typeof localStorage !== "undefined" ? localStorage.getItem(ROUTINE_SHELVES_KEY) : null;
    return raw ? { ...DEFAULT_ROUTINE_SHELVES, ...JSON.parse(raw) } : DEFAULT_ROUTINE_SHELVES;
  } catch {
    return DEFAULT_ROUTINE_SHELVES;
  }
}

function writeRoutineShelves(shelves: RoutineShelves): void {
  try {
    localStorage.setItem(ROUTINE_SHELVES_KEY, JSON.stringify(shelves));
  } catch {
    // Shelf state is a convenience; ignore storage errors.
  }
}

function byUpdatedDesc(a: WorkThread, b: WorkThread): number {
  return (b.updated_at ?? "").localeCompare(a.updated_at ?? "");
}

function bySnoozeAsc(a: WorkThread, b: WorkThread): number {
  return (a.snoozed_until ?? "").localeCompare(b.snoozed_until ?? "");
}

/** Avatars shown on the Group Chat row before the rest are counted. */
const STACK = 3;

/** A lone preview fills the row's full tile; several shrink so they can overlap. */
const stackSize = (count: number) => (count > 1 ? 22 : 30);

interface Props {
  agent: Agent | null;
  profile: UserProfile;
  onProfile: () => void;
  groupChat: GroupChatSummary | null;
  groupChatUnread: boolean;
  chatUnread: boolean;
  navPreviews: NavPreviews;
  directChats: GroupChatDirectChat[];
  directUnread: Set<string>;
  onOpenDirect: (participantId: string) => void;
  page: Page;
  status: Status | null;
  loading: boolean;
  disabled: boolean;
  closeRef: React.RefObject<HTMLButtonElement | null>;
  onClose: () => void;
  onRefresh: () => void;
  onPage: (page: Page["name"]) => void;
  desktopHost?: string;
  onServerSettings?: () => void;
  workThreads?: WorkThread[];
  workMachinesCount?: number;
  onOpenWorkThread?: (threadId: string) => void;
  onNewWorkThread?: (initialMode?: "work" | "routine") => void;
  onSettleWorkThread?: (threadId: string) => void;
  onUnsettleWorkThread?: (threadId: string) => void;
  onWakeWorkThread?: (threadId: string) => void;
  sidebarMode?: SidebarMode;
  onSidebarModeChange?: (mode: SidebarMode) => void;
  routines?: RoutineView[];
  routineHostTimezone?: string | null;
  runningRoutineRuns?: RoutineRunSummary[];
  settledRoutineRuns?: RoutineRunSummary[];
  settledRoutineRunsTotal?: number;
  settledRoutineRunsHasMore?: boolean;
  loadingMoreSettledRuns?: boolean;
  unreadFailedRoutineRuns?: number;
  heartbeatPulsing?: boolean;
  onOpenRoutine?: (routineId: string) => void;
  onOpenRoutineRun?: (runId: string) => void;
  onLoadMoreSettledRuns?: () => void;
}

export default function Sidebar(props: Props) {
  const { agent, page, status, loading, disabled } = props;
  const sheet = useAgentPet(agent?.key ?? "");
  const key = agent?.key ?? "";
  const { recentSpace, plugins } = props.navPreviews;
  const pluginTrouble = plugins.some((server) => server.enabled && server.status === "error");
  // Until Group Chat answers, the agent is the only other member worth showing.
  const groupMembers = props.groupChat
    ? props.groupChat.participants.filter(isParticipantActive)
    : key ? [{ kind: "kadan_agent" as const, agent_key: key, handle: key, pet: null }] : [];
  const [query, setQuery] = useState("");
  const [shelves, setShelves] = useState<Shelves>(() => readShelves());
  const [settledLimit, setSettledLimit] = useState(SETTLED_PAGE);
  const [projects, setProjects] = useState<WorkProject[]>([]);
  const [localMode, setLocalMode] = useState<SidebarMode>("threads");
  const [routineShelves, setRoutineShelves] = useState<RoutineShelves>(() => readRoutineShelves());

  const activeMode: SidebarMode = props.sidebarMode ?? localMode;
  const workThreads = props.workThreads ?? [];
  const routines = props.routines ?? [];
  const runningRoutineRuns = props.runningRoutineRuns ?? [];
  const settledRoutineRuns = props.settledRoutineRuns ?? [];
  const unreadFailedCount = props.unreadFailedRoutineRuns ?? 0;

  // Project names and badges are shown on each thread row; reload when a thread
  // points at a project we have not seen yet.
  const unknownProject = workThreads.some((t) => !projects.some((p) => p.id === t.project_id));
  useEffect(() => {
    if (!key || !unknownProject) return;
    let cancelled = false;
    void listWorkProjects()
      .then((list) => {
        if (!cancelled) setProjects(list);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [key, unknownProject, workThreads.length]);

  const projectById = new Map(projects.map((p) => [p.id, p]));
  const distinctMachineIds = new Set<string>();
  for (const t of workThreads) {
    if (t.machine_id) distinctMachineIds.add(t.machine_id);
  }
  for (const p of projects) {
    if (p.machine_id) distinctMachineIds.add(p.machine_id);
  }
  const multiComputer = (props.workMachinesCount ?? 0) >= 2 || distinctMachineIds.size >= 2;
  const searching = query.trim().length > 0;
  const visible = workThreads.filter((t) => {
    const project = projectById.get(t.project_id);
    return matchesThreadQuery(
      t,
      query,
      project?.title ?? "",
      t.machine_name ?? project?.machine_name ?? "",
    );
  });
  const buckets = groupThreadsByBucket(visible);
  buckets.default.sort(byUpdatedDesc);
  buckets.working.sort(byUpdatedDesc);
  buckets.snoozed.sort(bySnoozeAsc);
  buckets.settled.sort(byUpdatedDesc);
  const isOpen = (shelf: Shelf) => shelves[shelf] || (searching && buckets[shelf].length > 0);

  const visibleRoutines = routines.filter((r) => matchesRoutineQuery(r, query));
  const groupedRoutines = groupRoutinesByBucket(visibleRoutines);
  const visibleRunningRuns = runningRoutineRuns.filter((run) => matchesRoutineRunQuery(run, query));
  const visibleSettledRuns = settledRoutineRuns.filter((run) => matchesRoutineRunQuery(run, query));
  const settledRunsCount = searching
    ? visibleSettledRuns.length
    : Math.max(props.settledRoutineRunsTotal ?? 0, visibleSettledRuns.length);
  const isRoutineShelfOpen = (shelf: RoutineShelf) => {
    const items = shelf === "running" ? visibleRunningRuns : visibleSettledRuns;
    return routineShelves[shelf] || (searching && items.length > 0);
  };

  function selectMode(next: SidebarMode) {
    setLocalMode(next);
    props.onSidebarModeChange?.(next);
  }

  function toggleShelf(shelf: Shelf) {
    setShelves((prev) => {
      const next = { ...prev, [shelf]: !prev[shelf] };
      writeShelves(next);
      return next;
    });
  }

  function toggleRoutineShelf(shelf: RoutineShelf) {
    setRoutineShelves((prev) => {
      const next = { ...prev, [shelf]: !prev[shelf] };
      writeRoutineShelves(next);
      return next;
    });
  }

  const serverDot = !status
    ? ""
    : status.tsuchi.state !== "ready" || status.hikari.state === "unavailable"
      ? "down"
      : status.hikari.state !== "ready"
        ? "warn"
        : "ready";
  const serverStatusText = !status
    ? "Checking server…"
    : status.tsuchi.state !== "ready"
      ? "Server offline"
      : status.hikari.state === "ready"
        ? "Server connected"
        : status.hikari.state === "model_required"
          ? "Model setup needed"
          : "Server attention";
  const serverTooltip = !status
    ? "Checking Kadan Server"
    : status.tsuchi.state !== "ready"
      ? status.tsuchi.message
      : status.hikari.state !== "ready"
        ? status.hikari.message
        : "Change Kadan Server host";

  const selectedWorkId = page.name === "work-thread" ? page.threadId : null;
  const selectedRoutineId = page.name === "routine" ? page.routineId : null;
  const selectedRoutineRunId = page.name === "routine-run" ? page.runId : null;

  function renderStatus(thread: WorkThread) {
    if (pendingRequestsFor(thread).length > 0) {
      return (
        <span className="work-row-status is-warn">
          <span className="work-row-dot" aria-hidden="true" />
          Needs input
        </span>
      );
    }
    if (isThreadActive(thread.run_status)) {
      return (
        <span className="work-row-status is-active">
          <Loader2 size={11} className="spin" aria-hidden="true" />
          {workStatusLabel(thread.run_status)}
        </span>
      );
    }
    if (thread.bucket === "snoozed") {
      const left = snoozeRemaining(thread.snoozed_until);
      return <span className="work-row-status">{left ? `Snoozed, ${left} left` : "Waking soon"}</span>;
    }
    if (thread.run_status === "failed") {
      return <span className="work-row-status is-error">Failed</span>;
    }
    return <span className="work-row-status">{workStatusLabel(thread.run_status)}</span>;
  }

  function renderThreadRow(thread: WorkThread) {
    const selected = selectedWorkId === thread.id;
    const project = projectById.get(thread.project_id);
    const projectTitle = project?.title ?? "Project";
    const computerName = thread.machine_name ?? project?.machine_name ?? null;
    const computerOffline = Boolean(
      thread.machine_id &&
        (thread.machine_online === false ||
          (thread.machine_online === undefined && project?.machine_online === false)),
    );
    let action: React.ReactNode = null;
    if (thread.bucket === "snoozed") {
      action = (
        <button
          type="button"
          className="work-row-action"
          aria-label={`Wake ${thread.title}`}
          title="Wake now"
          onClick={(e) => {
            e.stopPropagation();
            props.onWakeWorkThread?.(thread.id);
          }}
        >
          <AlarmClockOff size={13} />
        </button>
      );
    } else if (thread.bucket === "settled") {
      action = (
        <button
          type="button"
          className="work-row-action"
          aria-label={`Unsettle ${thread.title}`}
          title="Un-settle"
          onClick={(e) => {
            e.stopPropagation();
            props.onUnsettleWorkThread?.(thread.id);
          }}
        >
          <ArchiveRestore size={13} />
        </button>
      );
    } else if (props.onSettleWorkThread && thread.bucket === "default") {
      action = (
        <button
          type="button"
          className="work-row-action"
          aria-label={`Settle ${thread.title}`}
          title="Settle"
          onClick={(e) => {
            e.stopPropagation();
            props.onSettleWorkThread?.(thread.id);
          }}
        >
          <Archive size={13} />
        </button>
      );
    }
    return (
      <div key={thread.id} className={`chat-row work-thread-row ${selected ? "selected" : ""}`}>
        <button
          className="chat-row-open"
          aria-current={selected ? "page" : undefined}
          onClick={() => props.onOpenWorkThread?.(thread.id)}
        >
          <span className="work-row-top">
            <span
              className="work-project-badge"
              style={{ "--project-h": projectHue(thread.project_id) } as React.CSSProperties}
              aria-hidden="true"
            >
              {projectInitials(projectTitle)}
            </span>
            <span className="work-row-project">
              {multiComputer && computerName ? `${projectTitle} · ${computerName}` : projectTitle}
            </span>
            {multiComputer && computerOffline && (
              <span
                className="work-machine-dot is-offline"
                title={`${computerName ?? "Computer"} is offline`}
                aria-label="Computer offline"
              />
            )}
            <time className="work-row-time" dateTime={thread.updated_at}>
              {relativeTime(thread.updated_at)}
            </time>
          </span>
          <span className="work-row-title">{thread.title}</span>
          <span className="work-row-meta">
            {renderStatus(thread)}
            <ProviderIcon harness={thread.harness} size={14} className="work-row-provider" />
          </span>
        </button>
        {action}
      </div>
    );
  }

  function renderRoutineRow(routine: RoutineView) {
    const selected = selectedRoutineId === routine.id;
    const recurring = isRecurringSchedule(routine.schedule);
    const fuzzy = isFuzzySchedule(routine.schedule);
    const nextLabel = formatRoutineNextRun(routine, props.routineHostTimezone);
    const plainSchedule = formatPlainScheduleSummary(routine.schedule);
    return (
      <div key={routine.id} className={`chat-row work-thread-row routine-row ${selected ? "selected" : ""}`}>
        <button
          type="button"
          className="chat-row-open"
          aria-current={selected ? "page" : undefined}
          onClick={() => props.onOpenRoutine?.(routine.id)}
        >
          <span className="work-row-title">{routine.title}</span>
          <span className="work-row-meta routine-row-meta">
            <span
              className={`routine-row-when ${fuzzy ? "is-fuzzy" : ""}`}
              title={plainSchedule}
            >
              {fuzzy ? `~${nextLabel}` : nextLabel}
            </span>
            {recurring && (
              <span
                className="routine-row-repeat"
                aria-label="Repeating"
                title={plainSchedule}
              >
                <Repeat size={11} aria-hidden="true" />
              </span>
            )}
          </span>
        </button>
      </div>
    );
  }

  function renderRoutineRunRow(run: RoutineRunSummary) {
    const selected = selectedRoutineRunId === run.id;
    const active = run.status === "queued" || run.status === "running";
    const failed = run.status === "failed";
    const unreadFailure = failed && !run.error_seen_at;
    const stamp = formatRunTimestamp(
      run.finished_at ?? run.started_at ?? run.created_at,
      props.routineHostTimezone,
    );
    return (
      <div
        key={run.id}
        className={`chat-row work-thread-row routine-run-row ${selected ? "selected" : ""} ${unreadFailure ? "is-unread-error" : ""}`}
      >
        <button
          type="button"
          className="chat-row-open"
          aria-current={selected ? "page" : undefined}
          onClick={() => props.onOpenRoutineRun?.(run.id)}
        >
          <span className="work-row-top">
            <span className="routine-run-source">
              {run.source === "heartbeat" ? (
                <>
                  <HeartPulse size={11} aria-hidden="true" />
                  Heartbeat
                </>
              ) : (
                "Routine"
              )}
            </span>
            <time className="work-row-time" dateTime={run.finished_at ?? run.created_at}>
              {stamp}
            </time>
          </span>
          <span className="work-row-title">{run.routine_title_snapshot}</span>
          <span className="work-row-meta">
            {active ? (
              <span className="work-row-status is-active">
                <Loader2 size={11} className="spin" aria-hidden="true" />
                {routineRunStatusLabel(run.status)}
              </span>
            ) : failed ? (
              <span className="routine-run-error-badge">
                <AlertCircle size={11} aria-hidden="true" />
                Failed
              </span>
            ) : (
              <span className="work-row-status">{routineRunStatusLabel(run.status)}</span>
            )}
            {unreadFailure && (
              <span
                className="routine-error-dot inline"
                aria-label="Unread failure"
                title="Unread failure"
              />
            )}
          </span>
        </button>
      </div>
    );
  }

  function renderShelf(shelf: Shelf, label: string, threads: WorkThread[]) {
    const open = isOpen(shelf);
    const shown = shelf === "settled" ? threads.slice(0, settledLimit) : threads;
    return (
      <div className="work-shelf" data-bucket={shelf}>
        <button
          type="button"
          className="work-shelf-toggle"
          aria-expanded={open}
          onClick={() => toggleShelf(shelf)}
        >
          <span className="work-shelf-label">{label}</span>
          <span className="work-shelf-count">{threads.length}</span>
          <ChevronDown size={13} className="work-shelf-chevron" aria-hidden="true" />
        </button>
        {open && (
          <div className="work-shelf-list">
            {shown.map((thread) => renderThreadRow(thread))}
            {shelf === "settled" && threads.length > shown.length && (
              <button
                type="button"
                className="work-show-more"
                onClick={() => setSettledLimit((n) => n + SETTLED_PAGE)}
              >
                Show more
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  function renderRoutineShelf(
    shelf: RoutineShelf,
    label: string,
    runs: RoutineRunSummary[],
    count: number,
  ) {
    const open = isRoutineShelfOpen(shelf);
    const showErrorDot = shelf === "settled" && unreadFailedCount > 0 && !open;
    return (
      <div className="work-shelf" data-routine-bucket={shelf}>
        <button
          type="button"
          className="work-shelf-toggle"
          aria-expanded={open}
          onClick={() => toggleRoutineShelf(shelf)}
        >
          <span className="work-shelf-label">{label}</span>
          {showErrorDot && (
            <span
              className="routine-error-dot inline"
              aria-label={`${unreadFailedCount} failed`}
            />
          )}
          <span className="work-shelf-count">{count}</span>
          <ChevronDown size={13} className="work-shelf-chevron" aria-hidden="true" />
        </button>
        {open && (
          <div className="work-shelf-list">
            {runs.length === 0 ? (
              <p className="panel-hint work-empty-hint">
                {searching ? "No matching runs" : "No past runs yet"}
              </p>
            ) : (
              runs.map((run) => renderRoutineRunRow(run))
            )}
            {shelf === "settled" && !searching && props.settledRoutineRunsHasMore && (
              <button
                type="button"
                className="work-show-more"
                disabled={props.loadingMoreSettledRuns}
                onClick={() => props.onLoadMoreSettledRuns?.()}
              >
                {props.loadingMoreSettledRuns ? "Loading…" : "Show more"}
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <>
      <div className="panel-head">
        <span className="brand">
          <span className="logo" aria-hidden="true"><i /><i /><i /><i /></span>
          Kadan
        </span>
        <button className="icon mobile-only" aria-label="Close navigation" ref={props.closeRef} onClick={props.onClose}>
          <X size={18} />
        </button>
      </div>
      <header className="panel-head">
        <label className="sidebar-search">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            aria-label={activeMode === "routines" ? "Search routines" : "Search threads"}
            placeholder={activeMode === "routines" ? "Search routines" : "Search threads"}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <button
          className={`icon sidebar-head-btn ${page.name === "work-new" ? "selected" : ""}`}
          aria-label={activeMode === "routines" ? "New routine or thread" : "New work thread"}
          title={activeMode === "routines" ? "New routine or thread" : "New thread"}
          disabled={!key}
          onClick={() => props.onNewWorkThread?.(activeMode === "routines" ? "routine" : "work")}
        >
          <SquarePen size={17} />
        </button>
      </header>
      <nav className="panel-nav" aria-label="Views">
        {props.directChats.map(({ participant }) => {
          const current = page.name === "direct" && page.participantId === participant.id;
          return (
            <button key={participant.id} className={`agent-link direct-link ${current ? "selected" : ""}`}
              aria-current={current ? "page" : undefined} onClick={() => props.onOpenDirect(participant.id)}>
              <ParticipantAvatar participant={participant} size={30} />
              <span className="agent-link-name">{participant.display_name}</span>
              {props.directUnread.has(participant.id) && (
                <span className="unread-dot" role="status" aria-label={`New messages from ${participant.display_name}`} />
              )}
            </button>
          );
        })}
        {agent && (
          <button className={`agent-link ${page.name === "chat" ? "selected" : ""}`} disabled={!key}
            aria-current={page.name === "chat" ? "page" : undefined} onClick={() => props.onPage("chat")}>
            <span className="agent-link-pet" aria-hidden="true">
              <Pet sheet={sheet} state={props.heartbeatPulsing ? "waiting" : "idle"} size={28} />
            </span>
            <span className="agent-link-name">{agent.name}</span>
            {props.chatUnread && <span className="unread-dot" role="status" aria-label="New messages" />}
          </button>
        )}
        <button className={`rich-nav-link group-chat-link ${page.name === "group-chat" ? "selected" : ""}`} disabled={!key}
          aria-current={page.name === "group-chat" ? "page" : undefined} onClick={() => props.onPage("group-chat")}>
          <span className="member-stack" aria-hidden="true">
            <UserAvatar profile={props.profile} size={22} />
            {groupMembers.slice(0, STACK - 1).map((member) => (
              <ParticipantAvatar key={member.handle} participant={member} size={22} />
            ))}
          </span>
          <span className="rich-nav-name">Group Chat</span>
          {groupMembers.length > STACK - 1 && (
            <span className="member-count" title={`${groupMembers.length + 1} members`}>
              +{groupMembers.length - (STACK - 1)}
            </span>
          )}
          {props.groupChatUnread && <span className="unread-dot" role="status" aria-label="New messages" />}
        </button>
        <button className={`rich-nav-link ${page.name === "space" ? "selected" : ""}`} disabled={!key}
          aria-current={page.name === "space" ? "page" : undefined} onClick={() => props.onPage("space")}>
          <span className="member-stack" aria-hidden="true">
            {recentSpace.length ? recentSpace.map((item) => (
              <SpaceItemTile key={item.id} agentKey={key} item={item} size={stackSize(recentSpace.length)} />
            )) : (
              <NavTile hue={174}><LayoutGrid size={16} /></NavTile>
            )}
          </span>
          <span className="rich-nav-name">Space</span>
        </button>
        <button className={`rich-nav-link ${page.name === "plugins" ? "selected" : ""}`} disabled={!key}
          aria-current={page.name === "plugins" ? "page" : undefined} onClick={() => props.onPage("plugins")}>
          <span className="member-stack" aria-hidden="true">
            {plugins.length ? plugins.slice(0, STACK).map((server) => (
              <PluginIcon key={server.id} preset={server.preset} name={server.name} size={stackSize(plugins.length)} />
            )) : (
              <NavTile hue={38}><Puzzle size={16} /></NavTile>
            )}
          </span>
          <span className="rich-nav-name">Plugins</span>
          {plugins.length > STACK && <span className="member-count">+{plugins.length - STACK}</span>}
          {pluginTrouble && (
            <span className="unread-dot warn" role="status" aria-label="A plugin needs attention" title="A plugin needs attention" />
          )}
        </button>
      </nav>

      <div className="sidebar-mode-bar">
        <div className="sidebar-mode-toggle" role="tablist" aria-label="Threads and routines">
          <button
            type="button"
            role="tab"
            aria-selected={activeMode === "threads"}
            className={`sidebar-mode-btn ${activeMode === "threads" ? "selected" : ""}`}
            onClick={() => selectMode("threads")}
          >
            Threads
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeMode === "routines"}
            className={`sidebar-mode-btn ${activeMode === "routines" ? "selected" : ""}`}
            onClick={() => selectMode("routines")}
          >
            <span>Routines</span>
            {unreadFailedCount > 0 && (
              <span
                className="routine-error-dot"
                role="status"
                aria-label={`${unreadFailedCount} failed routine ${unreadFailedCount === 1 ? "run" : "runs"}`}
                title={`${unreadFailedCount} failed routine ${unreadFailedCount === 1 ? "run" : "runs"}`}
              />
            )}
          </button>
        </div>
      </div>

      {activeMode === "threads" ? (
        <section className="panel-scroll work-sidebar" aria-label="Work threads">
          <div className="work-active" data-bucket="default">
            {buckets.default.length === 0 ? (
              <p className="panel-hint work-empty-hint">
                {searching ? "No threads found" : "No active threads"}
              </p>
            ) : (
              buckets.default.map((thread) => renderThreadRow(thread))
            )}
          </div>
          <div className="work-shelves">
            {buckets.working.length > 0 && renderShelf("working", "Working", buckets.working)}
            {buckets.snoozed.length > 0 && renderShelf("snoozed", "Snoozed", buckets.snoozed)}
            {renderShelf("settled", "Settled", buckets.settled)}
          </div>
        </section>
      ) : (
        <section className="panel-scroll work-sidebar routine-sidebar" aria-label="Routines">
          {visibleRunningRuns.length > 0 &&
            renderRoutineShelf("running", "Running", visibleRunningRuns, visibleRunningRuns.length)}

          <div className="routine-bucket-group" data-routine-bucket="upcoming">
            {groupedRoutines.upcoming.length > 0 ? (
              <>
                <div className="routine-group-label">Upcoming</div>
                {groupedRoutines.upcoming.map((routine) => renderRoutineRow(routine))}
              </>
            ) : (
              groupedRoutines.later.length === 0 && (
                <p className="panel-hint work-empty-hint">
                  {searching ? "No routines found" : "No routines scheduled"}
                </p>
              )
            )}
          </div>

          {groupedRoutines.later.length > 0 && (
            <div className="routine-bucket-group" data-routine-bucket="later">
              <div className="routine-group-label">Later</div>
              {groupedRoutines.later.map((routine) => renderRoutineRow(routine))}
            </div>
          )}

          <div className="work-shelves">
            {renderRoutineShelf("settled", "Settled", visibleSettledRuns, settledRunsCount)}
          </div>
        </section>
      )}

      <footer className="panel-foot">
        <button className="profile-link" onClick={props.onProfile} title="Your name and pet">
          <UserAvatar profile={props.profile} size={30} className="profile-link-pet" />
          <span className="profile-link-name">{props.profile.display_name}</span>
          <span className="agent-link-hint">You</span>
        </button>
        <div className="sidebar-server-row">
          <button
            className={`server-settings-trigger ${page.name === "settings" ? "selected" : ""}`}
            aria-current={page.name === "settings" ? "page" : undefined}
            onClick={() => props.onPage("settings")}
            title={serverTooltip}
          >
            <Settings size={15} />
            <span className="server-settings-nav">
              <span className="server-settings-label">
                <span>Settings</span>
                <span className={`dot ${serverDot}`} aria-hidden="true" />
              </span>
              {props.desktopHost ? (
                <small>{props.desktopHost.replace(/^https?:\/\//, "")}</small>
              ) : (
                <small>{serverStatusText}</small>
              )}
            </span>
          </button>
          <button className="icon services-refresh" aria-label="Refresh server status and agent" title="Refresh"
            disabled={disabled} onClick={props.onRefresh}>
            <RefreshCw size={14} className={loading ? "spin" : ""} />
          </button>
        </div>
      </footer>
    </>
  );
}
