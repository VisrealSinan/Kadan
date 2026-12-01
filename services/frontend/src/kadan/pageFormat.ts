/*
 * The page editor's formatting buttons. Pages are stored as Markdown; these helpers write
 * that formatting for the person so they never have to type it.
 */

export type PageFormat = "bold" | "heading" | "list";

export interface Edit {
  text: string;
  start: number;
  end: number;
}

const LINE_PREFIX: Record<Exclude<PageFormat, "bold">, string> = {
  heading: "## ",
  list: "- ",
};

function toggleBold(text: string, start: number, end: number): Edit {
  if (text.slice(start - 2, start) === "**" && text.slice(end, end + 2) === "**") {
    return { text: text.slice(0, start - 2) + text.slice(start, end) + text.slice(end + 2), start: start - 2, end: end - 2 };
  }
  const selected = text.slice(start, end);
  if (selected.length >= 4 && selected.startsWith("**") && selected.endsWith("**")) {
    return { text: text.slice(0, start) + selected.slice(2, -2) + text.slice(end), start, end: end - 4 };
  }
  // Keep surrounding spaces outside the markers so "**word **" never happens.
  const lead = selected.length - selected.trimStart().length;
  const trail = selected.length - selected.trimEnd().length;
  const from = start + lead;
  const to = Math.max(from, end - trail);
  return {
    text: `${text.slice(0, from)}**${text.slice(from, to)}**${text.slice(to)}`,
    start: from + 2,
    end: to + 2,
  };
}

function toggleLines(text: string, start: number, end: number, prefix: string): Edit {
  const blockStart = text.lastIndexOf("\n", start - 1) + 1;
  const stop = end > start && text[end - 1] === "\n" ? end - 1 : end;
  const newline = text.indexOf("\n", stop);
  const blockEnd = newline === -1 ? text.length : newline;
  const lines = text.slice(blockStart, blockEnd).split("\n");
  const used = lines.filter((line) => line.trim() || lines.length === 1);
  const strip = prefix === "## " ? /^#{1,6} / : /^[-*] /;
  const remove = used.every((line) => line.startsWith(prefix));
  const next = lines.map((line) => {
    if (!line.trim() && lines.length > 1) return line;
    if (remove) return line.slice(prefix.length);
    return prefix + line.replace(strip, "");
  }).join("\n");
  const changed = text.slice(0, blockStart) + next + text.slice(blockEnd);
  if (lines.length === 1 && start === end) {
    const cursor = Math.max(blockStart, start + next.length - lines[0].length);
    return { text: changed, start: cursor, end: cursor };
  }
  return { text: changed, start: blockStart, end: blockStart + next.length };
}

/** Bold, heading or bullet list, on or off for the selection. */
export function applyFormat(text: string, start: number, end: number, format: PageFormat): Edit {
  return format === "bold" ? toggleBold(text, start, end) : toggleLines(text, start, end, LINE_PREFIX[format]);
}

/** A web address with "https://" added when the person left it off. */
export function normalizeLink(address: string): string {
  const value = address.trim();
  if (!value) return "";
  return /^[a-z][a-z0-9+.-]*:/i.test(value) ? value : `https://${value}`;
}

/** Turns the selection into a link, or adds the address itself when nothing is selected. */
export function insertLink(text: string, start: number, end: number, address: string, label = ""): Edit {
  const url = normalizeLink(address);
  const words = (label || text.slice(start, end)).trim() || url;
  const link = `[${words.replace(/[[\]]/g, "\\$&")}](${url.replace(/[()\s]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase().padStart(2, "0")}`)})`;
  return { text: text.slice(0, start) + link + text.slice(end), start: start + link.length, end: start + link.length };
}
