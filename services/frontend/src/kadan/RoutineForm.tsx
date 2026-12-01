import { useState } from "react";
import { CalendarClock, Clock, Repeat } from "lucide-react";
import ProblemMessage from "./ProblemMessage";
import {
  WEEKDAY_CHIPS,
  buildSchedulePayload,
  defaultScheduleFormState,
  formatPlainScheduleSummary,
  type IntervalUnit,
  type RecurringCadence,
  type RoutineSchedule,
  type RoutineScheduleFormState,
  type TimerUnit,
} from "./routines";

export interface RoutineFormSubmitPayload {
  title: string | null;
  instructions: string;
  schedule: RoutineSchedule;
  only_when_idle: boolean;
}

interface Props {
  initialTitle?: string;
  initialInstructions?: string;
  initialSchedule?: RoutineScheduleFormState;
  initialOnlyWhenIdle?: boolean;
  hostTimezone?: string | null;
  submitLabel: string;
  submittingLabel?: string;
  busy?: boolean;
  /** A problem from saving, shown with `ProblemMessage`. */
  externalError?: unknown;
  onCancel?: () => void;
  onSubmit: (payload: RoutineFormSubmitPayload) => Promise<void> | void;
}

const TIMER_PRESETS: readonly { label: string; amount: number; unit: TimerUnit }[] = [
  { label: "15 min", amount: 15, unit: "minutes" },
  { label: "30 min", amount: 30, unit: "minutes" },
  { label: "1 hour", amount: 1, unit: "hours" },
  { label: "2 hours", amount: 2, unit: "hours" },
];

const CADENCE_OPTIONS: readonly { value: RecurringCadence; label: string }[] = [
  { value: "interval", label: "Every…" },
  { value: "daily", label: "Daily" },
  { value: "weekdays", label: "Weekdays" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
];

type NumericField = "timerAmount" | "intervalAmount" | "dayOfMonth" | "jitterMinutes";

function parseStrictPositiveInt(raw: string): number {
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return Number.NaN;
  return Number.parseInt(trimmed, 10);
}

export default function RoutineForm({
  initialTitle = "",
  initialInstructions = "",
  initialSchedule,
  initialOnlyWhenIdle = false,
  hostTimezone,
  submitLabel,
  submittingLabel = "Saving…",
  busy = false,
  externalError = "",
  onCancel,
  onSubmit,
}: Props) {
  const [title, setTitle] = useState(initialTitle);
  const [instructions, setInstructions] = useState(initialInstructions);
  const [schedule, setSchedule] = useState<RoutineScheduleFormState>(
    () => initialSchedule ?? defaultScheduleFormState(),
  );
  const [numericInputs, setNumericInputs] = useState<Record<NumericField, string>>(() => {
    const start = initialSchedule ?? defaultScheduleFormState();
    return {
      timerAmount: String(start.timerAmount),
      intervalAmount: String(start.intervalAmount),
      dayOfMonth: String(start.dayOfMonth),
      jitterMinutes: String(start.jitterMinutes),
    };
  });
  const [onlyWhenIdle, setOnlyWhenIdle] = useState(initialOnlyWhenIdle);
  const [validationError, setValidationError] = useState("");

  const isOnce = schedule.mode === "once_exact" || schedule.mode === "once_timer";
  const built = buildSchedulePayload(schedule, hostTimezone);
  const schedulePreview = built.schedule ? formatPlainScheduleSummary(built.schedule) : null;

  function patchSchedule(patch: Partial<RoutineScheduleFormState>) {
    setSchedule((prev) => ({ ...prev, ...patch }));
    if (validationError) setValidationError("");
  }

  function handleNumericChange(field: NumericField, raw: string) {
    setNumericInputs((prev) => ({ ...prev, [field]: raw }));
    patchSchedule({ [field]: parseStrictPositiveInt(raw) });
  }

  function setNumericValue(field: NumericField, value: number) {
    setNumericInputs((prev) => ({ ...prev, [field]: String(value) }));
    patchSchedule({ [field]: value });
  }

  function toggleWeekday(day: number) {
    setSchedule((prev) => {
      const exists = prev.weekdays.includes(day);
      const next = exists
        ? prev.weekdays.filter((d) => d !== day)
        : [...prev.weekdays, day].sort((a, b) => a - b);
      return { ...prev, weekdays: next };
    });
    if (validationError) setValidationError("");
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!instructions.trim()) {
      setValidationError("Tell your agent what to do before saving this routine.");
      return;
    }
    const result = buildSchedulePayload(schedule, hostTimezone);
    if (!result.schedule) {
      setValidationError(result.error ?? "Check the schedule settings and try again.");
      return;
    }
    setValidationError("");
    const trimmedTitle = title.trim();
    await onSubmit({
      title: trimmedTitle ? trimmedTitle : null,
      instructions: instructions.trim(),
      schedule: result.schedule,
      only_when_idle: onlyWhenIdle,
    });
  }

  const shownError = validationError || externalError;

  return (
    <form className="routine-form" onSubmit={(event) => void handleSubmit(event)}>
      <ProblemMessage error={shownError} />

      <div className="routine-field">
        <label htmlFor="routine-instructions">What should your agent do?</label>
        <textarea
          id="routine-instructions"
          rows={4}
          value={instructions}
          disabled={busy}
          placeholder="For example: Check my notes each morning and message me anything urgent."
          onChange={(event) => {
            setInstructions(event.target.value);
            if (validationError) setValidationError("");
          }}
        />
      </div>

      <div className="routine-field">
        <label htmlFor="routine-title">Title</label>
        <input
          id="routine-title"
          type="text"
          maxLength={500}
          value={title}
          disabled={busy}
          placeholder="Optional — named automatically if left blank"
          onChange={(event) => setTitle(event.target.value)}
        />
      </div>

      <fieldset className="routine-schedule-box" disabled={busy}>
        <legend>When should it run?</legend>

        <div className="routine-segment" role="group" aria-label="Once or repeating">
          <button
            type="button"
            className={isOnce ? "selected" : ""}
            aria-pressed={isOnce}
            onClick={() =>
              patchSchedule({
                mode: schedule.mode === "once_timer" ? "once_timer" : "once_exact",
              })
            }
          >
            <Clock size={14} aria-hidden="true" />
            Once
          </button>
          <button
            type="button"
            className={!isOnce ? "selected" : ""}
            aria-pressed={!isOnce}
            onClick={() => patchSchedule({ mode: "recurring" })}
          >
            <Repeat size={14} aria-hidden="true" />
            Repeating
          </button>
        </div>

        {isOnce ? (
          <div className="routine-schedule-body">
            <div className="routine-subsegment" role="group" aria-label="One-time timing type">
              <button
                type="button"
                className={schedule.mode === "once_exact" ? "selected" : ""}
                aria-pressed={schedule.mode === "once_exact"}
                onClick={() => patchSchedule({ mode: "once_exact" })}
              >
                Date &amp; time
              </button>
              <button
                type="button"
                className={schedule.mode === "once_timer" ? "selected" : ""}
                aria-pressed={schedule.mode === "once_timer"}
                onClick={() => patchSchedule({ mode: "once_timer" })}
              >
                Timer
              </button>
            </div>

            {schedule.mode === "once_exact" ? (
              <div className="routine-inline-row">
                <label className="routine-inline-field">
                  <span>Date</span>
                  <input
                    type="date"
                    aria-label="Date"
                    value={schedule.date}
                    onChange={(event) => patchSchedule({ date: event.target.value })}
                  />
                </label>
                <label className="routine-inline-field">
                  <span>Time</span>
                  <input
                    type="time"
                    aria-label="Time"
                    value={schedule.time}
                    onChange={(event) => patchSchedule({ time: event.target.value })}
                  />
                </label>
              </div>
            ) : (
              <div className="routine-timer-controls">
                <div className="routine-inline-row">
                  <label className="routine-inline-field">
                    <span>Run in</span>
                    <div className="routine-amount-pair">
                      <input
                        type="number"
                        aria-label="Timer duration"
                        min={1}
                        max={schedule.timerUnit === "hours" ? 8760 : 525600}
                        step={1}
                        value={numericInputs.timerAmount}
                        onChange={(event) => handleNumericChange("timerAmount", event.target.value)}
                      />
                      <select
                        aria-label="Timer unit"
                        value={schedule.timerUnit}
                        onChange={(event) =>
                          patchSchedule({ timerUnit: event.target.value as TimerUnit })
                        }
                      >
                        <option value="minutes">Minutes</option>
                        <option value="hours">Hours</option>
                      </select>
                    </div>
                  </label>
                </div>
                <div className="routine-chip-row" aria-label="Quick timers">
                  {TIMER_PRESETS.map((preset) => {
                    const active =
                      schedule.timerAmount === preset.amount && schedule.timerUnit === preset.unit;
                    return (
                      <button
                        key={preset.label}
                        type="button"
                        className={`routine-chip ${active ? "selected" : ""}`}
                        onClick={() => {
                          setNumericValue("timerAmount", preset.amount);
                          patchSchedule({ timerUnit: preset.unit });
                        }}
                      >
                        In {preset.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="routine-schedule-body">
            <div className="routine-chip-row" role="group" aria-label="Repeat frequency">
              {CADENCE_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className={`routine-chip ${schedule.cadence === option.value ? "selected" : ""}`}
                  aria-pressed={schedule.cadence === option.value}
                  onClick={() => patchSchedule({ cadence: option.value })}
                >
                  {option.label}
                </button>
              ))}
            </div>

            {schedule.cadence === "interval" ? (
              <div className="routine-inline-row">
                <label className="routine-inline-field">
                  <span>Repeat every</span>
                  <div className="routine-amount-pair">
                    <input
                      type="number"
                      aria-label="Repeat interval"
                      min={1}
                      max={schedule.intervalUnit === "hours" ? 720 : 43200}
                      step={1}
                      value={numericInputs.intervalAmount}
                      onChange={(event) =>
                        handleNumericChange("intervalAmount", event.target.value)
                      }
                    />
                    <select
                      aria-label="Repeat interval unit"
                      value={schedule.intervalUnit}
                      onChange={(event) =>
                        patchSchedule({ intervalUnit: event.target.value as IntervalUnit })
                      }
                    >
                      <option value="minutes">Minutes</option>
                      <option value="hours">Hours</option>
                    </select>
                  </div>
                </label>
              </div>
            ) : (
              <>
                <div className="routine-inline-row">
                  <label className="routine-inline-field">
                    <span>Time of day</span>
                    <input
                      type="time"
                      aria-label="Time of day"
                      value={schedule.time}
                      onChange={(event) => patchSchedule({ time: event.target.value })}
                    />
                  </label>
                  {schedule.cadence === "monthly" && (
                    <label className="routine-inline-field">
                      <span>Day of month</span>
                      <input
                        type="number"
                        aria-label="Day of month"
                        min={1}
                        max={31}
                        step={1}
                        value={numericInputs.dayOfMonth}
                        onChange={(event) => handleNumericChange("dayOfMonth", event.target.value)}
                      />
                    </label>
                  )}
                </div>
                {schedule.cadence === "monthly" && schedule.dayOfMonth > 28 && (
                  <p className="routine-hint">
                    In shorter months, this runs on the last day of the month.
                  </p>
                )}
                {schedule.cadence === "weekly" && (
                  <div className="routine-weekday-group">
                    <span className="routine-sublabel">Days of the week</span>
                    <div className="routine-chip-row" role="group" aria-label="Days of the week">
                      {WEEKDAY_CHIPS.map((chip) => {
                        const selected = schedule.weekdays.includes(chip.day);
                        return (
                          <button
                            key={chip.day}
                            type="button"
                            className={`routine-chip day-chip ${selected ? "selected" : ""}`}
                            aria-pressed={selected}
                            aria-label={chip.label}
                            onClick={() => toggleWeekday(chip.day)}
                          >
                            {chip.short}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </>
            )}

            <div className="routine-fuzzy-box">
              <label className="routine-checkbox">
                <input
                  type="checkbox"
                  checked={schedule.fuzzy}
                  onChange={(event) => patchSchedule({ fuzzy: event.target.checked })}
                />
                <span>Around this time</span>
              </label>
              {schedule.fuzzy ? (
                <div className="routine-fuzzy-detail">
                  <label className="routine-fuzzy-window">
                    <span>Window: ±</span>
                    <input
                      type="number"
                      aria-label="Around this time window in minutes"
                      min={1}
                      max={180}
                      step={1}
                      value={numericInputs.jitterMinutes}
                      onChange={(event) => handleNumericChange("jitterMinutes", event.target.value)}
                    />
                    <span>minutes</span>
                  </label>
                  <p className="routine-hint">
                    {Number.isInteger(schedule.jitterMinutes) && schedule.jitterMinutes >= 1
                      ? `Runs at a slightly different minute each time within ±${schedule.jitterMinutes} min so it feels more natural.`
                      : "Enter a window between 1 and 180 minutes."}
                  </p>
                </div>
              ) : (
                <p className="routine-hint">
                  Turn on to pick a slightly different minute each time instead of the exact clock
                  tick.
                </p>
              )}
            </div>
          </div>
        )}
      </fieldset>

      <label className="routine-checkbox routine-idle-check">
        <input
          type="checkbox"
          checked={onlyWhenIdle}
          disabled={busy}
          onChange={(event) => setOnlyWhenIdle(event.target.checked)}
        />
        <span>
          <strong>Only run when nothing else is busy</strong>
          <small>Skips or waits if you’re actively chatting or another task is running.</small>
        </span>
      </label>

      {schedulePreview && (
        <div className="routine-preview" role="status">
          <CalendarClock size={15} aria-hidden="true" />
          <span>{schedulePreview}</span>
        </div>
      )}

      <div className="routine-form-actions">
        {onCancel && (
          <button type="button" disabled={busy} onClick={onCancel}>
            Cancel
          </button>
        )}
        <button type="submit" className="primary" disabled={busy || !instructions.trim()}>
          {busy ? submittingLabel : submitLabel}
        </button>
      </div>
    </form>
  );
}
