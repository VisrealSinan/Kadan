const PROGRESSIVE: Record<string, string> = {
  delete: "Deleting",
  disconnect: "Disconnecting",
  discard: "Discarding",
  move: "Moving",
  remove: "Removing",
  replace: "Replacing",
};

/**
 * The busy label for a confirm button, from its leading verb:
 * "Remove" → "Removing…", "Move to Trash" → "Moving to Trash…". Unknown verbs show "Working…".
 */
export function confirmBusyLabel(confirm: string): string {
  const [verb = "", ...rest] = confirm.trim().split(/\s+/);
  const progressive = PROGRESSIVE[verb.toLowerCase()];
  return progressive ? `${[progressive, ...rest].join(" ")}…` : "Working…";
}
