import { useEffect, useState } from "react";
import Pet from "./Pet.tsx";
import { cycleLength, type PetSheet, type PetState } from "./pet";
import { animationGroups, animationLabel, lookLabel, playlist } from "./petLabels";

interface Props {
  sheet: PetSheet;
  /** False while the atlas is still loading. */
  ready?: boolean;
  failed?: boolean;
}

/** Plays through every animation by itself; "See all animations" picks one, or a look pose on sheets that have them. */
export default function PetStage({ sheet, ready = true, failed = false }: Props) {
  const [picked, setPicked] = useState<PetState | null>(null);
  const [look, setLook] = useState<number | undefined>(undefined);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  const directions = sheet.version >= 2;
  const groups = animationGroups(sheet.version);
  const list = playlist(sheet.version);
  const playing = picked === null && look === undefined;
  const current = picked ?? list[step % list.length];

  useEffect(() => {
    if (!playing || !ready) return;
    const timer = window.setTimeout(() => setStep((index) => (index + 1) % list.length), Math.max(2 * cycleLength(current), 2000));
    return () => clearTimeout(timer);
  }, [playing, ready, current, list.length]);

  return (
    <div className="pet-stage">
      <div className="pet-stage-dial">
        {ready ? <Pet sheet={sheet} size={192} grounded look={directions}
          state={look === undefined ? current : "idle"} lookDirection={look} />
          : <p role="status" className="quiet">{failed ? "Can't show this pet's preview." : "Loading preview…"}</p>}
        {ready && open && directions && <div className="pet-look-ring" role="group" aria-label="Look around">
          {Array.from({ length: 16 }, (_, index) => {
            const angle = index * 22.5;
            const radians = (angle * Math.PI) / 180;
            const label = `Look ${lookLabel(angle)}`;
            return <button key={angle} type="button" aria-pressed={look === angle} aria-label={label} title={label}
              className={index % 4 === 0 ? "cardinal" : ""}
              style={{ left: `${50 + 46 * Math.sin(radians)}%`, top: `${50 - 46 * Math.cos(radians)}%` }}
              onClick={() => setLook(look === angle ? undefined : angle)} />;
          })}
        </div>}
      </div>
      {ready && <p className="pet-stage-caption" aria-live="polite">
        {look === undefined ? animationLabel(current) : `Looking ${lookLabel(look)}`}
      </p>}
      <details className="pet-stage-all" onToggle={(event) => {
        const isOpen = event.currentTarget.open;
        setOpen(isOpen);
        if (!isOpen) setLook(undefined);
      }}>
        <summary>See all animations</summary>
        <div className="pet-stage-list">
          <div className="choice pet-stage-controls">
            <button type="button" className={playing ? "selected" : ""} aria-pressed={playing}
              onClick={() => { setPicked(null); setLook(undefined); }}>Play all</button>
          </div>
          {groups.map((group) => <div key={group.label} className="pet-stage-group" role="group" aria-label={group.label}>
            {groups.length > 1 && <span className="pet-stage-group-label">{group.label}</span>}
            <div className="choice pet-stage-controls">
              {group.animations.map((animation) => {
                const selected = look === undefined && picked === animation.value;
                return <button key={animation.value} type="button" className={selected ? "selected" : ""} aria-pressed={selected}
                  onClick={() => { setPicked(animation.value); setLook(undefined); }}>{animation.label}</button>;
              })}
            </div>
          </div>)}
          {directions && <p className="field-hint pet-stage-hint">Choose a dot to see your pet look that way. Choose it again to resume the animation.</p>}
        </div>
      </details>
    </div>
  );
}
