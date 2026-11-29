import { useEffect, useState } from "react";
import {
  AlertCircle,
  CalendarClock,
  ChevronRight,
  Clock,
  Pencil,
  Repeat,
  RotateCw,
  Trash2,
} from "lucide-react";
import { ApiError } from "./api";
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
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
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
          setError(
            err.message || "This routine no longer exists. It may have already been cancelled.",
          );
        } else {
          setError((err as Error).message || "Could not load this routine.");
        }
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
        setError(
          err.message || "This routine no longer exists. It may have already been cancelled.",
        );
        onChanged();
      } else if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
        setSaveError(
          "This routine was updated somewhere else. Reload it to see the latest version before saving.",
        );
      } else {
        setSaveError((err as Error).message || "Could not save changes.");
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
      <div className="center-empty" role="status">
        <span className="sr-only">Loading routine</span>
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
        <h2>Could not open this routine</h2>
        <p className="center-hint">{error || "It may have already been cancelled."}</p>
        <button
          type="button"
          className="primary"
          onClick={triggerReload}
        >
          <RotateCw size={15} />
          Try again
        </button>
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
          <span className="work-status-badge">
            {recurring ? <Repeat size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}
            {fuzzy ? `~${nextRunLabel}` : nextRunLabel}
          </span>
          {routine.only_when_idle && (
            <span className="work-status-badge">Only when idle</span>
          )}
        </div>
        <div className="work-thread-controls">
          {!editing && (
            <button
              type="button"
              className="work-header-pill"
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
            className="work-header-pill is-danger"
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
          {error && (
            <div className="banner inline" role="alert">
              <span>{error}</span>
              <button type="button" disabled={saving} onClick={triggerReload}>
                <RotateCw size={14} aria-hidden="true" />
                Try again
              </button>
            </div>
          )}

          {conflict && (
            <div className="banner inline" role="alert">
              <span>
                This routine was updated somewhere else. Reload it to see the latest version before
                saving your changes.
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={triggerReload}
              >
                <RotateCw size={14} aria-hidden="true" />
                Reload routine
              </button>
            </div>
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
                  <p className="routine-empty">No past runs yet.</p>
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
                            <span className={`routine-status-pill status-${run.status}`}>
                              {run.status === "failed" && <AlertCircle size={12} aria-hidden="true" />}
                              {routineRunStatusLabel(run.status)}
                            </span>
                            <span className="routine-history-time">{stamp}</span>
                            {run.posted_to_primary_chat && (
                              <span className="routine-meta-tag">Sent to chat</span>
                            )}
                          </div>
                          {run.status === "failed" && run.error && (
                            <p className="routine-history-error">{run.error}</p>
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
