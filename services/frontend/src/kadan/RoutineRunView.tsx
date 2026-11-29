import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowUpRight,
  Bell,
  CalendarClock,
  ChevronRight,
  HeartPulse,
  MessageSquare,
  RotateCw,
  Square,
  Wrench,
} from "lucide-react";
import Markdown from "./Markdown";
import {
  acknowledgeRoutineRun,
  formatAuditToolName,
  formatRunTimestamp,
  getRoutineRun,
  isRoutineRunActive,
  routineEventKindLabel,
  routineRunStatusLabel,
  routineSourceLabel,
  stopRoutineRun,
  type RoutineAuditEntry,
  type RoutineRunDetail,
  type RoutineRunSummary,
} from "./routines";

interface Props {
  agentKey: string;
  runId: string;
  hostTimezone?: string | null;
  onOpenRoutine: (routineId: string) => void;
  onOpenChat: () => void;
  onChanged: () => void;
  onAcknowledged?: (run: RoutineRunSummary, unreadFailedCount: number) => void;
}

const LIVE_POLL_MS = 1500;
const MAX_ERROR_BACKOFF_MS = 10000;

function formatJsonPreview(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function isResultError(data: Record<string, unknown> | unknown[] | null): boolean {
  if (!data || Array.isArray(data)) return false;
  if (data.ok === false || data.is_error === true) return true;
  if (typeof data.error === "string" && data.error.trim().length > 0) return true;
  return false;
}

function AuditEntryRow({
  entry,
  hostTimezone,
}: {
  entry: RoutineAuditEntry;
  hostTimezone?: string | null;
}) {
  const timeLabel = formatRunTimestamp(entry.created_at, hostTimezone);

  if (entry.kind === "assistant") {
    return (
      <article className="work-item work-item-assistant routine-audit-message">
        <div className="routine-audit-entry-head">
          <strong>Agent note</strong>
          <time dateTime={entry.created_at}>{timeLabel}</time>
        </div>
        {entry.content ? <Markdown>{entry.content}</Markdown> : null}
      </article>
    );
  }

  if (entry.kind === "tool_call") {
    const label = formatAuditToolName(entry.tool);
    const hasArgs = entry.arguments && Object.keys(entry.arguments).length > 0;
    return (
      <details className="work-item work-item-step work-item-tool">
        <summary>
          <Wrench size={13} aria-hidden="true" />
          <span className="work-step-label">Used {label}</span>
          <span className="routine-step-time">{timeLabel}</span>
          {hasArgs && <ChevronRight size={13} className="work-step-chevron" aria-hidden="true" />}
        </summary>
        {hasArgs && <pre className="work-code-block">{formatJsonPreview(entry.arguments)}</pre>}
      </details>
    );
  }

  if (entry.kind === "tool_result") {
    const label = formatAuditToolName(entry.tool);
    const failed = isResultError(entry.data);
    const text = entry.data ? formatJsonPreview(entry.data) : "";
    return (
      <details className={`work-item work-item-step work-item-tool ${failed ? "is-error" : ""}`}>
        <summary>
          <Wrench size={13} aria-hidden="true" />
          <span className="work-step-label">
            {failed ? `${label} ran into a problem` : `${label} finished`}
          </span>
          {failed && <span className="work-pill error">Failed</span>}
          <span className="routine-step-time">{timeLabel}</span>
          {text && <ChevronRight size={13} className="work-step-chevron" aria-hidden="true" />}
        </summary>
        {text && <pre className="work-code-block">{text}</pre>}
      </details>
    );
  }

  if (entry.kind === "event") {
    const summaryText = entry.content || formatAuditToolName(entry.name);
    const raw = entry.data ? formatJsonPreview(entry.data) : "";
    return (
      <details className="work-item work-item-step routine-audit-event">
        <summary>
          <Bell size={13} aria-hidden="true" />
          <span className="work-step-label">{summaryText}</span>
          <span className="routine-step-time">{timeLabel}</span>
          {raw && <ChevronRight size={13} className="work-step-chevron" aria-hidden="true" />}
        </summary>
        {raw && <pre className="work-code-block">{raw}</pre>}
      </details>
    );
  }

  const obsLabel = formatAuditToolName(entry.name);
  const obsBody = entry.data ? formatJsonPreview(entry.data) : "";
  return (
    <details className="work-item work-item-step">
      <summary>
        <Bell size={13} aria-hidden="true" />
        <span className="work-step-label">{obsLabel}</span>
        <span className="routine-step-time">{timeLabel}</span>
        {obsBody && <ChevronRight size={13} className="work-step-chevron" aria-hidden="true" />}
      </summary>
      {obsBody && <pre className="work-code-block">{obsBody}</pre>}
    </details>
  );
}

export default function RoutineRunView({
  agentKey,
  runId,
  hostTimezone,
  onOpenRoutine,
  onOpenChat,
  onChanged,
  onAcknowledged,
}: Props) {
  const [detail, setDetail] = useState<RoutineRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [stopping, setStopping] = useState(false);
  const [reloadCount, setReloadCount] = useState(0);
  const acknowledgedRef = useRef<string | null>(null);
  const callbacksRef = useRef({ onChanged, onAcknowledged });
  useEffect(() => {
    callbacksRef.current = { onChanged, onAcknowledged };
  }, [onChanged, onAcknowledged]);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let wasActive = false;
    let consecutiveErrors = 0;

    async function poll() {
      try {
        const next = await getRoutineRun(agentKey, runId);
        if (cancelled) return;
        consecutiveErrors = 0;
        setDetail(next);
        setError("");
        setLoading(false);

        const activeNow = isRoutineRunActive(next.status);
        if (wasActive && !activeNow) {
          callbacksRef.current.onChanged();
        }
        wasActive = activeNow;

        if (
          next.status === "failed" &&
          !next.error_seen_at &&
          acknowledgedRef.current !== next.id
        ) {
          acknowledgedRef.current = next.id;
          void acknowledgeRoutineRun(agentKey, next.id)
            .then((ack) => {
              if (cancelled) return;
              setDetail((prev) =>
                prev && prev.id === ack.run.id
                  ? { ...prev, error_seen_at: ack.run.error_seen_at }
                  : prev,
              );
              callbacksRef.current.onAcknowledged?.(ack.run, ack.unread_failed_count);
            })
            .catch(() => {
              if (acknowledgedRef.current === next.id) {
                acknowledgedRef.current = null;
              }
            });
        }

        if (activeNow && !cancelled) {
          timer = setTimeout(() => void poll(), LIVE_POLL_MS);
        }
      } catch (err) {
        if (!cancelled) {
          const message = (err as Error).message || "Could not load this run.";
          setError(
            wasActive
              ? `Live updates paused: ${message} Retrying automatically.`
              : message,
          );
          setLoading(false);
          if (wasActive) {
            consecutiveErrors += 1;
            const delay = Math.min(
              LIVE_POLL_MS * 2 ** Math.min(consecutiveErrors, 3),
              MAX_ERROR_BACKOFF_MS,
            );
            timer = setTimeout(() => void poll(), delay);
          }
        }
      }
    }

    void poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [agentKey, runId, reloadCount]);

  async function handleStop() {
    if (!detail || stopping) return;
    setStopping(true);
    try {
      const updated = await stopRoutineRun(agentKey, detail.id);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              status: updated.status,
              finished_at: updated.finished_at,
              updated_at: updated.updated_at,
            }
          : prev,
      );
      onChanged();
    } catch (err) {
      setError((err as Error).message || "Could not stop this run.");
    } finally {
      setStopping(false);
    }
  }

  if (loading) {
    return (
      <div className="center-empty" role="status">
        <span className="sr-only">Loading run details</span>
        <span className="loader" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="center-empty">
        <h2>Could not open this run</h2>
        <p className="center-hint">{error || "This run record could not be found."}</p>
        <button
          type="button"
          className="primary"
          onClick={() => {
            setLoading(true);
            setReloadCount((n) => n + 1);
          }}
        >
          <RotateCw size={15} />
          Try again
        </button>
      </div>
    );
  }

  const active = isRoutineRunActive(detail.status);
  const statusLabel = routineRunStatusLabel(detail.status);
  const timestamp = formatRunTimestamp(
    detail.finished_at ?? detail.started_at ?? detail.created_at,
    hostTimezone,
  );
  const sourceLabel = routineSourceLabel(detail.source);

  return (
    <div className="routine-view">
      <header className="work-thread-header routine-header">
        <div className="work-thread-heading">
          <h2 title={detail.routine_title_snapshot}>{detail.routine_title_snapshot}</h2>
          <span className={`work-status-badge status-${detail.status}`}>
            {active && <span className="work-status-pulse" aria-hidden="true" />}
            {statusLabel}
          </span>
          {detail.source === "routine" && detail.routine_exists && detail.routine_id ? (
            <button
              type="button"
              className="routine-source-link"
              onClick={() => onOpenRoutine(detail.routine_id!)}
            >
              <CalendarClock size={13} aria-hidden="true" />
              {sourceLabel}
              <ArrowUpRight size={12} aria-hidden="true" />
            </button>
          ) : (
            <span className="routine-source-tag">
              {detail.source === "heartbeat" ? (
                <HeartPulse size={13} aria-hidden="true" />
              ) : (
                <CalendarClock size={13} aria-hidden="true" />
              )}
              {detail.source === "routine" && !detail.routine_exists
                ? `${sourceLabel} (cancelled)`
                : sourceLabel}
            </span>
          )}
        </div>

        <div className="work-thread-controls">
          {detail.posted_to_primary_chat && (
            <button type="button" className="work-header-pill" onClick={onOpenChat}>
              <MessageSquare size={14} aria-hidden="true" />
              View in chat
            </button>
          )}
          {active && (
            <button
              type="button"
              className="work-header-pill is-danger"
              disabled={stopping}
              onClick={() => void handleStop()}
            >
              <Square size={12} fill="currentColor" aria-hidden="true" />
              {stopping ? "Stopping…" : "Stop"}
            </button>
          )}
        </div>
      </header>

      <div className="routine-view-body">
        <div className="routine-view-inner">
          {error && (
            <div className="banner inline" role="alert">
              <span>{error}</span>
              <button
                type="button"
                onClick={() => setReloadCount((n) => n + 1)}
              >
                <RotateCw size={14} aria-hidden="true" />
                Retry
              </button>
            </div>
          )}

          {detail.status === "failed" && (
            <div className="routine-failure-banner" role="alert">
              <div className="routine-failure-head">
                <AlertCircle size={16} aria-hidden="true" />
                <strong>This run couldn’t finish</strong>
              </div>
              <p>{detail.error || "An unexpected problem stopped this run."}</p>
              {detail.error_details && detail.error_details !== detail.error && (
                <details className="routine-failure-details">
                  <summary>Show details</summary>
                  <pre className="work-code-block">{detail.error_details}</pre>
                </details>
              )}
            </div>
          )}

          <div className="routine-run-meta-bar">
            <span>{timestamp}</span>
            {detail.started_at && detail.finished_at && (
              <span>
                Started {formatRunTimestamp(detail.started_at, hostTimezone)}
              </span>
            )}
            {detail.posted_to_primary_chat && (
              <span>Posted an update to your main chat</span>
            )}
          </div>

          <details className="routine-card routine-instructions-disclosure">
            <summary>
              {detail.source === "heartbeat" ? "What triggered this check" : "Instructions"}
            </summary>
            <p className="routine-instructions-body">{detail.instructions_snapshot}</p>
          </details>

          <section className="routine-audit-section" aria-label="Activity transcript">
            <h3 className="routine-section-heading">Activity</h3>
            {detail.transcript.length === 0 ? (
              active ? (
                <div className="work-working-row" role="status">
                  <span className="work-working-dots" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                  Waiting for activity…
                </div>
              ) : (
                <p className="routine-empty">No steps were recorded for this run.</p>
              )
            ) : (
              <div className="routine-audit-list">
                {detail.transcript.map((entry, idx) => (
                  <AuditEntryRow
                    key={`${entry.kind}-${entry.created_at}-${idx}`}
                    entry={entry}
                    hostTimezone={hostTimezone}
                  />
                ))}
                {active && (
                  <div className="work-working-row" role="status">
                    <span className="work-working-dots" aria-hidden="true">
                      <i />
                      <i />
                      <i />
                    </span>
                    {statusLabel}…
                  </div>
                )}
              </div>
            )}
          </section>

          {detail.events.length > 0 && (
            <section className="routine-card" aria-label="Follow-up updates">
              <h3>Follow-up updates</h3>
              <div className="routine-events-list">
                {detail.events.map((ev) => (
                  <div key={ev.id} className="routine-event-row">
                    <div className="routine-event-head">
                      <strong>{routineEventKindLabel(ev.kind)}</strong>
                      <time dateTime={ev.created_at}>
                        {formatRunTimestamp(ev.created_at, hostTimezone)}
                      </time>
                    </div>
                    <p className="routine-event-content">{ev.content}</p>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
