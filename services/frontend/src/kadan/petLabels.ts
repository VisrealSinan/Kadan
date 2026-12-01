import { ROWS, type PetState, type PetVersion } from "./pet.ts";
import type { PetJob } from "./types";

// Plain names for pet animations, look poses and creation states.

export interface AnimationGroup {
  label: string;
  animations: { value: PetState; label: string }[];
}

const names: Record<PetState, string> = {
  idle: "Resting",
  waving: "Waving",
  jumping: "Jumping",
  "running-right": "Running right",
  "running-left": "Running left",
  running: "Working",
  waiting: "Waiting",
  review: "Checking",
  failed: "Upset",
  drowsy: "Drowsy",
  sleeping: "Sleeping",
  dreaming: "Dreaming",
  stretching: "Stretching",
  reading: "Reading",
  writing: "Writing",
  happy: "Happy",
  proud: "Proud",
  excited: "Excited",
  laughing: "Laughing",
  flirty: "Flirty",
  shy: "Shy",
  caring: "Caring",
  confused: "Confused",
  startled: "Startled",
  smug: "Smug",
  sad: "Sad",
  annoyed: "Annoyed",
};

const everyday: PetState[] = ["idle", "waving", "jumping", "running-right", "running-left", "running", "waiting", "review", "failed"];
const byRow = (start: number, end: number) => (Object.keys(ROWS) as PetState[])
  .filter((value) => ROWS[value].row >= start && ROWS[value].row < end);
const entry = (value: PetState) => ({ value, label: names[value] });

const ANIMATION_GROUPS: AnimationGroup[] = [
  { label: "Everyday", animations: everyday.map(entry) },
  { label: "Sleep and activity", animations: byRow(11, 17).map(entry) },
  { label: "Feelings", animations: byRow(17, 29).map(entry) },
];

/** The animation groups a sheet of this version can play. */
export const animationGroups = (version: PetVersion) => (version === 3 ? ANIMATION_GROUPS : ANIMATION_GROUPS.slice(0, 1));

/** Every animation the sheet can play, in preview order. */
export const playlist = (version: PetVersion) => animationGroups(version).flatMap((group) => group.animations.map(({ value }) => value));

export const animationLabel = (state: string) => names[state as PetState] ?? state;

const LOOKS = [
  "up", "up, a little right", "up and right", "right, a little up",
  "right", "right, a little down", "down and right", "down, a little right",
  "down", "down, a little left", "down and left", "left, a little down",
  "left", "left, a little up", "up and left", "up, a little left",
];

/** Plain direction for one of the 16 look poses, 22.5° apart clockwise from up. */
export const lookLabel = (angle: number) => LOOKS[Math.round((((angle % 360) + 360) % 360) / 22.5) % 16];

/** Name of a part of a pet that can be redrawn: an animation, a look half, or (older pets) one pose. */
export function partLabel(name: string): string {
  if (name === "look-0") return "Looking right";
  if (name === "look-1") return "Looking left";
  if (!name.includes("/")) return animationLabel(name);
  const [animation, index] = name.split("/");
  const label = animation.startsWith("look-")
    ? `Looking ${lookLabel(Number(animation.slice(5)) * 180 + Number(index) * 22.5)}`
    : animationLabel(animation);
  return `${label} · pose ${Number(index) + 1}`;
}

export const PET_STATUS: Record<PetJob["status"], string> = {
  queued: "Waiting to start",
  running: "Drawing…",
  cancelling: "Stopping…",
  cancelled: "Stopped",
  interrupted: "Paused",
  failed: "Drawing failed",
  ready: "Ready",
};

/** Lost connections and gateway timeouts: worth retrying quietly. */
export function isConnectionHiccup(error: unknown): boolean {
  if (typeof error !== "object" || error === null) return false;
  const { name, message, status } = error as { name?: unknown; message?: unknown; status?: unknown };
  if (typeof status === "number") return [0, 502, 503, 504].includes(status);
  return name === "TypeError" && typeof message === "string"
    && /failed to fetch|networkerror|load failed|network request failed/i.test(message);
}
