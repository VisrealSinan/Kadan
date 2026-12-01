import { useEffect, useState } from "react";
import { CalendarClock, ChevronRight, Clock, Pencil, Repeat, Trash2 } from "lucide-react";
import { ApiError } from "./api";
import { cantFind, retryable } from "./problem";
import ProblemMessage from "./ProblemMessage";
import { Button, EmptyState, Loading, Notice, StatusPill } from "./ui";
import { runStatusTone } from "./work";
import ConfirmDialog from "./ConfirmDialog";
import RoutineForm, { type RoutineFormSubmitPayload } from "./RoutineForm";
import { aroundLabel } from "./sidebarLabels";
import {
  cancelRoutine,
  formatPlainScheduleSummary,
  formatRoutineNextRun,
  formatRunTimestamp,
  getRoutine,
  isFuzzySchedule,
  isRecurringSchedule,
  routineRunStatusLabel,
  scheduleToFormState,
  updateRoutine,
  type RoutineDetailResponse,
} from "./routines";

interface Props {
  agentKey: string;
  routineId: string;
  onOpenRun: (runId: string) => void;
  onChanged: () => void;
  /** Leaves this page for the routines list: after Delete, or from a routine that is gone. */
  onCancelled: () => void;
}

export default function RoutineDetailView({
  agentKey,
  routineId,
  onOpenRun,
  onChanged,
  onCancelled,
}: Props) {
  const [detail, setDetail] = useState<RoutineDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>("");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<unknown>("");
  const [conflict, setConflict] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [reloadCount, setReloadCount] = useState(0);

  /** Loads the routine again. Keeps the page on screen when it is already showing. */
  function reload() {
    setError("");
    setReloadCount((n) => n + 1);
  }

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const next = await getRoutine(agentKey, routineId);
        if (cancelled) return;
        setDetail(next);
        setError("");
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setDetail(null);
          setEditing(false);
          setConflict(false);
          setSaveError("");
        }
        setError(err);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [agentKey, routineId, reloadCount]);

  function stopEditing() {
    setEditing(false);
    setSaveError("");
    setConflict(false);
  }

  async function handleSave(payload: RoutineFormSubmitPayload) {
    if (!detail) return;
    setSaving(true);
    setSaveError("");
    setConflict(false);
    try {
      const updated = await updateRoutine(agentKey, detail.routine.id, {
        title: payload.title ?? "",
        instructions: payload.instructions,
        schedule: payload.schedule,
        only_when_idle: payload.only_when_idle,
        expected_version: detail.routine.version,
      });
      setDetail((prev) => (prev ? { ...prev, routine: updated } : prev));
      setEditing(false);
      setError("");
      onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setDetail(null);
        stopEditing();
        setError(err);
        onChanged();
      } else if (err instanceof ApiError && err.status === 409) {
        // Load the latest version into the form so the person can check it and save again.
        setConflict(true);
        reload();
      } else {
        setSaveError(retryable(err, () => void handleSave(payload)));
      }
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    if (!detail) return;
    await cancelRoutine(agentKey, detail.routine.id, detail.routine.version);
    onChanged();
    onCancelled();
  }

  if (loading) {
    return <Loading fill>Loading routine…</Loading>;
  }

  if (!detail) {
    const gone = error instanceof ApiError && error.status === 404;
    return (
      <div className="center-stage">
        <h2>Can't open this routine</h2>
        <ProblemMessage
          error={error || cantFind("routine")}
          about={{ item: "routine" }}
          onRetry={gone ? undefined : reload}
        />
        <Button variant="primary" onClick={onCancelled}>
          Back to routines
        </Button>
      </div>
    );
  }

  const { routine, host_timezone: hostTimezone, recent_runs: pastRuns } = detail;
  const fuzzy = isFuzzySchedule(routine.schedule);
  const nextRun = formatRoutineNextRun(routine, hostTimezone);
  const nextRunLabel = fuzzy ? aroundLabel(nextRun) : nextRun;
  const plainSchedule = formatPlainScheduleSummary(routine.schedule);
  const recurring = isRecurringSchedule(routine.schedule);

  return (
    <div className="routine-view">
      <header className="work-thread-header routine-header">
        <div className="work-thread-heading">
          <h2 title={routine.title}>{routine.title}</h2>
          <StatusPill>
            {recurring ? (
              <Repeat size={12} aria-hidden="true" />
            ) : (
              <Clock size={12} aria-hidden="true" />
            )}
            {nextRunLabel}
          </StatusPill>
        </div>
        <div className="work-thread-controls">
          {!editing && (
            <Button
              onClick={() => {
                setSaveError("");
                setConflict(false);
                setEditing(true);
              }}
            >
              <Pencil size={14} aria-hidden="true" />
              Edit
            </Button>
          )}
          <Button variant="danger" disabled={saving} onClick={() => setConfirmDelete(true)}>
            <Trash2 size={14} aria-hidden="true" />
            Delete
          </Button>
        </div>
      </header>

      <div className="routine-view-body">
        <div className="routine-view-inner">
          <ProblemMessage
            error={error}
            about={{ item: "routine" }}
            onRetry={reload}
            retrying={saving}
          />

          {editing ? (
            <section className="routine-card">
              <h3>Edit routine</h3>
              {conflict && (
                <Notice tone="warning">
                  This routine changed while you were editing. Check the latest version and save again.
                </Notice>
              )}
              <RoutineForm
                key={`${routine.id}:v${routine.version}`}
                initialTitle={routine.title}
                initialInstructions={routine.instructions}
                initialSchedule={scheduleToFormState(routine.schedule)}
                initialOnlyWhenIdle={routine.only_when_idle}
                hostTimezone={hostTimezone}
                submitLabel="Save"
                busy={saving}
                externalError={saveError}
                onCancel={stopEditing}
                onSubmit={handleSave}
              />
            </section>
          ) : (
            <>
              <section className="routine-card">
                <div className="routine-schedule-overview">
                  <div className="routine-meta-row">
                    <CalendarClock size={16} aria-hidden="true" />
                    <div>
                      <strong>{plainSchedule}</strong>
                      <p className="routine-meta-sub">
                        Next run: {nextRunLabel}
                        {routine.last_run_at
                          ? ` · Last run: ${formatRunTimestamp(routine.last_run_at, hostTimezone)}`
                          : ""}
                      </p>
                    </div>
                  </div>
                  {routine.only_when_idle && (
                    <p className="routine-idle-note">
                      {recurring
                        ? "Skips a run while you're chatting or a task is running."
                        : "Waits while you're chatting or a task is running."}
                    </p>
                  )}
                </div>
              </section>

              <section className="routine-card">
                <h3>Instructions</h3>
                <p className="routine-instructions-body">{routine.instructions}</p>
              </section>

              <section className="routine-card">
                <h3>Past runs</h3>
                {pastRuns.length === 0 ? (
                  <EmptyState>No past runs yet.</EmptyState>
                ) : (
                  <div className="routine-history-list">
                    {pastRuns.map((run) => {
                      const stamp = formatRunTimestamp(
                        run.finished_at ?? run.started_at ?? run.created_at,
                        hostTimezone,
                      );
                      return (
                        <button
                          key={run.id}
                          type="button"
                          className={`routine-history-row status-${run.status}`}
                          onClick={() => onOpenRun(run.id)}
                        >
                          <div className="routine-history-main">
                            <StatusPill tone={runStatusTone(run.status)}>
                              {routineRunStatusLabel(run.status)}
                            </StatusPill>
                            <span className="routine-history-time">{stamp}</span>
                            {run.posted_to_primary_chat && (
                              <span className="routine-meta-tag">Sent to chat</span>
                            )}
                          </div>
                          <ChevronRight
                            size={15}
                            className="routine-history-chevron"
                            aria-hidden="true"
                          />
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>
            </>
          )}
        </div>
      </div>

      {confirmDelete && (
        <ConfirmDialog
          title={`Delete "${routine.title}"?`}
          message="It won't run again. This can't be undone."
          confirm="Delete"
          onConfirm={handleDelete}
          onClose={() => setConfirmDelete(false)}
        />
      )}
    </div>
  );
}
