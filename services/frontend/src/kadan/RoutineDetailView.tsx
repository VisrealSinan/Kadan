import { useEffect, useState } from "react";
import {
  CalendarClock,
  ChevronRight,
  Clock,
  Pencil,
  Repeat,
  RotateCw,
  Trash2,
} from "lucide-react";
import { ApiError } from "./api";
import { cantFind, retryable } from "./problem";
import ProblemMessage from "./ProblemMessage";
import { EmptyState, Loading, Notice, StatusPill } from "./ui";
import { runStatusTone } from "./work";
import ConfirmDialog from "./ConfirmDialog";
import RoutineForm, { type RoutineFormSubmitPayload } from "./RoutineForm";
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
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [reloadCount, setReloadCount] = useState(0);

  function triggerReload() {
    setError("");
    setLoading(true);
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
        setConflict(false);
        setSaveError("");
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
        setEditing(false);
        setConflict(false);
        setSaveError("");
        setError(err);
        onChanged();
      } else if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
        setSaveError(
          "This routine changed somewhere else.",
        );
      } else {
        setSaveError(retryable(err, () => void handleSave(payload)));
      }
    } finally {
      setSaving(false);
    }
  }

  async function handleCancelRoutine() {
    if (!detail) return;
    await cancelRoutine(agentKey, detail.routine.id, detail.routine.version);
    onChanged();
    onCancelled();
  }

  if (loading) {
    return (
      <Loading fill>Loading routine…</Loading>
    );
  }

  if (!detail) {
    return (
      <div className="center-stage">
        <h2>Can't open this routine</h2>
        <ProblemMessage error={error || cantFind("routine")} about={{ item: "routine" }}
          onRetry={triggerReload} />
      </div>
    );
  }

  const { routine, host_timezone: hostTimezone, recent_runs: recentRuns } = detail;
  const nextRunLabel = formatRoutineNextRun(routine, hostTimezone);
  const plainSchedule = formatPlainScheduleSummary(routine.schedule);
  const fuzzy = isFuzzySchedule(routine.schedule);
  const recurring = isRecurringSchedule(routine.schedule);

  return (
    <div className="routine-view">
      <header className="work-thread-header routine-header">
        <div className="work-thread-heading">
          <h2 title={routine.title}>{routine.title}</h2>
          <StatusPill>
            {recurring ? <Repeat size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
            {fuzzy ? `~${nextRunLabel}` : nextRunLabel}
          </StatusPill>
          {routine.only_when_idle && (
            <StatusPill>Only when idle</StatusPill>
          )}
        </div>
        <div className="work-thread-controls">
          {!editing && (
            <button
              type="button"
              className="button"
              onClick={() => {
                setSaveError("");
                setConflict(false);
                setEditing(true);
              }}
            >
              <Pencil size={14} aria-hidden="true" />
              Edit
            </button>
          )}
          <button
            type="button"
            className="button danger"
            disabled={saving}
            onClick={() => setConfirmCancel(true)}
          >
            <Trash2 size={14} aria-hidden="true" />
            Cancel routine
          </button>
        </div>
      </header>

      <div className="routine-view-body">
        <div className="routine-view-inner">
          <ProblemMessage error={error} about={{ item: "routine" }} onRetry={triggerReload} retrying={saving} />

          {conflict && (
            <Notice
              tone="warning"
              actions={
                <button
                  type="button"
                  disabled={saving}
                  onClick={triggerReload}
                >
                  <RotateCw size={14} aria-hidden="true" />
                  Reload routine
                </button>
              }
            >
              This routine changed somewhere else.
            </Notice>
          )}

          {editing ? (
            <section className="routine-card">
              <h3>Edit routine</h3>
              <RoutineForm
                key={`${routine.id}:v${routine.version}`}
                initialTitle={routine.title}
                initialInstructions={routine.instructions}
                initialSchedule={scheduleToFormState(routine.schedule)}
                initialOnlyWhenIdle={routine.only_when_idle}
                hostTimezone={hostTimezone}
                submitLabel="Save changes"
                submittingLabel="Saving…"
                busy={saving}
                externalError={conflict ? "" : saveError}
                onCancel={() => {
                  setEditing(false);
                  setSaveError("");
                  setConflict(false);
                }}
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
                        Next run: {fuzzy ? `Around ${nextRunLabel}` : nextRunLabel}
                        {routine.last_run_at
                          ? ` · Last ran ${formatRunTimestamp(routine.last_run_at, hostTimezone)}`
                          : ""}
                      </p>
                    </div>
                  </div>
                  {routine.only_when_idle && (
                    <p className="routine-idle-note">
                      Only runs when nothing else is busy.
                    </p>
                  )}
                </div>
              </section>

              <section className="routine-card">
                <h3>Instructions</h3>
                <p className="routine-instructions-body">{routine.instructions}</p>
              </section>

              <section className="routine-card">
                <h3>Recent runs</h3>
                {recentRuns.length === 0 ? (
                  <EmptyState>No past runs yet.</EmptyState>
                ) : (
                  <div className="routine-history-list">
                    {recentRuns.map((run) => {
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
                          {run.status === "failed" && run.error && (
                            <p className="routine-history-error">This run didn't finish.</p>
                          )}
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

      {confirmCancel && (
        <ConfirmDialog
          title="Cancel this routine?"
          message="This removes the schedule so it won’t run again. Past run history in Settled is kept."
          confirm="Cancel routine"
          onConfirm={handleCancelRoutine}
          onClose={() => setConfirmCancel(false)}
        />
      )}
    </div>
  );
}
