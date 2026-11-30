// Codex pet atlas contract: 8 columns of 192x208 cells. v1 sheets have the 9
// standard rows; v2 adds two look rows and v3 adds expressive animations.
export type PetVersion = 1 | 2 | 3;
export type PetState =
  | "idle"
  | "running-right"
  | "running-left"
  | "waving"
  | "jumping"
  | "failed"
  | "waiting"
  | "running"
  | "review"
  | "drowsy"
  | "sleeping"
  | "dreaming"
  | "stretching"
  | "reading"
  | "writing"
  | "happy"
  | "proud"
  | "excited"
  | "laughing"
  | "flirty"
  | "shy"
  | "caring"
  | "confused"
  | "startled"
  | "smug"
  | "sad"
  | "annoyed";

export interface PetSheet {
  url: string;
  version: PetVersion;
  pixelated?: boolean;
  animations?: { name: PetState; row: number; durations: number[] }[];
}

export const COLUMNS = 8;
export const CELL_RATIO = 208 / 192;

const frames = (count: number, each: number, last: number) => [
  ...Array<number>(count - 1).fill(each),
  last,
];

export const ROWS: Record<PetState, { row: number; durations: number[] }> = {
  idle: { row: 0, durations: [280, 110, 110, 140, 140, 320] },
  "running-right": { row: 1, durations: frames(8, 120, 220) },
  "running-left": { row: 2, durations: frames(8, 120, 220) },
  waving: { row: 3, durations: frames(4, 140, 280) },
  jumping: { row: 4, durations: frames(5, 140, 280) },
  failed: { row: 5, durations: frames(8, 140, 240) },
  waiting: { row: 6, durations: frames(6, 150, 260) },
  running: { row: 7, durations: frames(6, 120, 220) },
  review: { row: 8, durations: frames(6, 150, 280) },
  drowsy: { row: 11, durations: [220, 180, 260, 220, 180, 260] },
  sleeping: { row: 12, durations: [320, 260, 260, 320, 260, 260] },
  dreaming: { row: 13, durations: [280, 200, 180, 280, 200, 240] },
  stretching: { row: 14, durations: [180, 180, 260, 220, 180, 240] },
  reading: { row: 15, durations: [220, 180, 180, 220, 180, 220] },
  writing: { row: 16, durations: [150, 150, 150, 150, 150, 240] },
  happy: { row: 17, durations: [140, 130, 130, 140, 130, 220] },
  proud: { row: 18, durations: [180, 150, 160, 180, 150, 260] },
  excited: { row: 19, durations: [110, 110, 110, 110, 110, 180] },
  laughing: { row: 20, durations: [120, 120, 120, 120, 120, 220] },
  flirty: { row: 21, durations: [180, 160, 180, 180, 160, 260] },
  shy: { row: 22, durations: [180, 160, 160, 180, 160, 260] },
  caring: { row: 23, durations: [200, 180, 180, 200, 180, 260] },
  confused: { row: 24, durations: [180, 160, 180, 180, 160, 260] },
  startled: { row: 25, durations: [100, 120, 140, 140, 220] },
  smug: { row: 26, durations: [180, 160, 160, 180, 160, 260] },
  sad: { row: 27, durations: [220, 200, 220, 220, 200, 280] },
  annoyed: { row: 28, durations: [160, 140, 160, 160, 140, 240] },
};

export const sheetRows = (version: PetVersion) => (version === 3 ? 29 : version === 2 ? 11 : 9);

export const cycleLength = (state: PetState) =>
  ROWS[state].durations.reduce((total, ms) => total + ms, 0);

/** Degrees clockwise from 12 o'clock for a screen-space vector. */
export function lookAngle(dx: number, dy: number) {
  return ((Math.atan2(dx, -dy) * 180) / Math.PI + 360) % 360;
}

/** Atlas cell for the nearest of the 16 look directions in rows 9 and 10. */
export function lookCell(angle: number) {
  const step = Math.round((((angle % 360) + 360) % 360) / 22.5) % 16;
  return { row: 9 + Math.floor(step / 8), column: step % 8 };
}

/** Background offsets that place one atlas cell in an element of any size. */
export function cellPosition(row: number, column: number, version: PetVersion) {
  return `${(column / (COLUMNS - 1)) * 100}% ${(row / (sheetRows(version) - 1)) * 100}%`;
}

const HUES = [350, 16, 38, 152, 174, 198, 222, 252, 276, 312];

/** Stable signature hue for an agent, shared by its hatchling and the UI accent. */
export function agentHue(key: string) {
  let hash = 0x811c9dc5;
  for (const char of key) hash = Math.imul(hash ^ char.charCodeAt(0), 0x01000193);
  return HUES[(hash >>> 0) % HUES.length];
}

const legacyStates: Partial<Record<PetState, PetState>> = {
  drowsy: "waiting",
  sleeping: "idle",
  dreaming: "idle",
  stretching: "idle",
  reading: "running",
  writing: "running",
  happy: "jumping",
  proud: "waving",
  excited: "jumping",
  laughing: "jumping",
  flirty: "waving",
  shy: "waiting",
  caring: "idle",
  confused: "review",
  startled: "waiting",
  smug: "waving",
  sad: "failed",
  annoyed: "waiting",
};

export function resolvePetState(state: PetState, version: PetVersion) {
  return version < 3 ? legacyStates[state] ?? state : state;
}

export function petSleepIndicator(state: PetState, version: PetVersion) {
  return version < 3 && (state === "sleeping" || state === "dreaming");
}
