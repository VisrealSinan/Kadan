import { useState } from "react";
import Pet from "./Pet.tsx";
import { ROWS, type PetSheet, type PetState } from "./pet";

const animations: { value: PetState; label: string }[] = [
  { value: "idle", label: "Idle" },
  { value: "waving", label: "Wave" },
  { value: "jumping", label: "Jump" },
  { value: "running-right", label: "Run right" },
  { value: "running-left", label: "Run left" },
  { value: "running", label: "Work" },
  { value: "waiting", label: "Wait" },
  { value: "review", label: "Review" },
  { value: "failed", label: "Failure" },
];
const groups = [
  { label: "Core", animations },
  ...([[11, 17, "Sleep & Activity"], [17, 29, "Emotions"]] as const).map(([start, end, label]) => ({
    label,
    animations: (Object.keys(ROWS) as PetState[])
      .filter((value) => ROWS[value].row >= start && ROWS[value].row < end)
      .map((value) => ({ value, label: value[0].toUpperCase() + value.slice(1) })),
  })),
];
const compass: Record<number, string> = { 0: "up", 90: "right", 180: "down", 270: "left" };

export const animationLabel = (state: string) =>
  groups.flatMap((group) => group.animations).find((animation) => animation.value === state)?.label ?? state;

interface Props {
  sheet: PetSheet;
  /** False while the atlas is still loading. */
  ready?: boolean;
  failed?: boolean;
}

/** Plays every animation of a sheet and, for sheets with look directions, all 16 look poses. */
export default function PetStage({ sheet, ready = true, failed = false }: Props) {
  const [state, setState] = useState<PetState>("idle");
  const [look, setLook] = useState<number | undefined>(undefined);
  const [group, setGroup] = useState(0);
  const directions = sheet.version >= 2;
  const visibleGroups = sheet.version === 3 ? groups : groups.slice(0, 1);
  const currentGroup = visibleGroups[group] ?? visibleGroups[0];
  const showDirections = directions && group === visibleGroups.length;
  return (
    <div className="pet-stage">
      <div className="pet-stage-dial">
        {ready ? <Pet sheet={sheet} size={192} grounded look={directions}
          state={look === undefined ? state : "idle"} lookDirection={look} />
          : <p role="status" className="quiet">{failed ? "The pet artwork could not be loaded." : "Loading artwork…"}</p>}
        {ready && showDirections && <div className="pet-look-ring" role="group" aria-label="Look directions">
          {Array.from({ length: 16 }, (_, index) => {
            const angle = index * 22.5;
            const radians = (angle * Math.PI) / 180;
            return <button key={angle} type="button" aria-pressed={look === angle}
              aria-label={`Look ${angle}°${compass[angle] ? ` (${compass[angle]})` : ""}`}
              title={`Look ${angle}°`}
              className={compass[angle] ? "cardinal" : ""}
              style={{ left: `${50 + 46 * Math.sin(radians)}%`, top: `${50 - 46 * Math.cos(radians)}%` }}
              onClick={() => setLook(look === angle ? undefined : angle)} />;
          })}
        </div>}
      </div>
      {(visibleGroups.length > 1 || directions) && <div className="pet-stage-controls" role="group" aria-label="Preview category">
        {[...visibleGroups.map(({ label }) => label), ...(directions ? ["Look directions"] : [])].map((label, index) =>
          <button key={label} type="button" className={`chip ${group === index ? "active" : ""}`}
            aria-pressed={group === index} onClick={() => {
              setGroup(index);
              setState(visibleGroups[index]?.animations[0].value ?? "idle");
              setLook(undefined);
            }}>{label}</button>)}
      </div>}
      {!showDirections && <div className="pet-stage-controls" role="group" aria-label={currentGroup.label}>
        {currentGroup.animations.map((animation) => <button key={animation.value} type="button"
          className={`chip ${look === undefined && state === animation.value ? "active" : ""}`}
          aria-pressed={look === undefined && state === animation.value}
          onClick={() => { setState(animation.value); setLook(undefined); }}>
          {animation.label}
        </button>)}
      </div>}
      {showDirections && <p className="field-hint pet-stage-hint">
        {look === undefined
          ? "Choose a dot to check a look direction, or move your cursor around the pet." : `Looking ${look}°. Choose the dot again to return to the animation.`}
      </p>}
    </div>
  );
}
