const PROGRESSIVE: Record<string, string> = {
  check: "Checking",
  connect: "Connecting",
  create: "Creating",
  delete: "Deleting",
  disconnect: "Disconnecting",
  discard: "Discarding",
  download: "Downloading",
  draw: "Drawing",
  finish: "Finishing",
  forget: "Forgetting",
  import: "Importing",
  move: "Moving",
  remove: "Removing",
  replace: "Replacing",
  restart: "Restarting",
  restore: "Restoring",
  run: "Running",
  save: "Saving",
  send: "Sending",
  sign: "Signing",
  start: "Starting",
  stop: "Stopping",
  try: "Trying",
  turn: "Turning",
  undo: "Undoing",
  update: "Updating",
};

/**
 * The one busy label for an action, from its leading verb:
 * "Save" → "Saving…", "Remove" → "Removing…", "Move to Trash" → "Moving to Trash…".
 * A verb missing from the map keeps its own words: "Approve" → "Approve…".
 * Add new verbs to the map instead of writing busy labels by hand.
 */
export function busyLabel(action: string): string {
  const [verb = "", ...rest] = action.trim().split(/\s+/);
  const progressive = PROGRESSIVE[verb.toLowerCase()];
  return `${progressive ? [progressive, ...rest].join(" ") : action.trim()}…`;
}

/** The busy label for a confirm button. Same as `busyLabel`. */
export const confirmBusyLabel = busyLabel;
