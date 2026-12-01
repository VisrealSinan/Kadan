import { useState, type ReactNode } from "react";
import { retryable } from "./problem";
import RoutineForm, { type RoutineFormSubmitPayload } from "./RoutineForm";
import { createRoutine, type RoutineView } from "./routines";

interface Props {
  agentKey: string;
  agentName: string;
  hostTimezone?: string | null;
  headerSlot?: ReactNode;
  onCreated: (routine: RoutineView) => void;
}

export default function NewRoutineView({
  agentKey,
  agentName,
  hostTimezone,
  headerSlot,
  onCreated,
}: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>("");

  async function handleSubmit(payload: RoutineFormSubmitPayload) {
    setBusy(true);
    setError("");
    try {
      const created = await createRoutine(agentKey, {
        title: payload.title,
        instructions: payload.instructions,
        schedule: payload.schedule,
        only_when_idle: payload.only_when_idle,
      });
      onCreated(created);
    } catch (err) {
      setError(retryable(err, () => void handleSubmit(payload)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="routine-view routine-new-view">
      <div className="routine-new-stage">
        {headerSlot}
        <h1 className="work-new-title">Schedule a routine</h1>
        <p className="work-new-sub">
          Tell {agentName} what to handle automatically on a timer or repeating schedule.
        </p>
        <div className="routine-new-card">
          <RoutineForm
            hostTimezone={hostTimezone}
            submitLabel="Create routine"
            submittingLabel="Creating…"
            busy={busy}
            externalError={error}
            onSubmit={handleSubmit}
          />
        </div>
      </div>
    </div>
  );
}
