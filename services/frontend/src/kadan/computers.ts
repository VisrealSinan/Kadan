import { harnessMachineStatus, type WorkHarness } from "./work";

/** The last folder name in a path ("C:\\Code\\Kadan" → "Kadan"). Drive roots keep their name ("C:\\"). */
export function folderBasename(path: string): string {
  const trimmed = path.trim().replace(/[\\/]+$/, "");
  if (!trimmed) return path;
  const idx = Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\"));
  return idx >= 0 ? trimmed.slice(idx + 1) || trimmed : trimmed;
}

export interface FolderCrumb {
  /** The folder name shown; `null` for the top of a Linux or macOS computer. */
  name: string | null;
  path: string;
}

/** Splits a folder location into the folders above it, top first, so each can be opened. */
export function folderCrumbs(path: string): FolderCrumb[] {
  if (!path) return [];
  const separator = path.includes("\\") && !path.startsWith("/") ? "\\" : "/";
  const parts = path.split(/[\\/]+/);
  const crumbs: FolderCrumb[] = [];
  let rest: string[];
  let base: string;

  if (path.startsWith("\\\\")) {
    // Network share: \\server\share is the top.
    const [server = "", share = ""] = parts.filter(Boolean);
    base = `\\\\${server}\\${share}\\`;
    crumbs.push({ name: share || server, path: base });
    rest = parts.filter(Boolean).slice(2);
  } else if (/^[A-Za-z]:$/.test(parts[0] ?? "")) {
    base = `${parts[0]}${separator}`;
    crumbs.push({ name: parts[0], path: base });
    rest = parts.slice(1).filter(Boolean);
  } else if (path.startsWith("/")) {
    base = "/";
    crumbs.push({ name: null, path: base });
    rest = parts.filter(Boolean);
  } else {
    base = "";
    rest = parts.filter(Boolean);
  }

  let current = base;
  for (const part of rest) {
    current = current && !current.endsWith(separator) ? `${current}${separator}${part}` : `${current}${part}`;
    crumbs.push({ name: part, path: current });
  }
  return crumbs;
}

/** One line for the coding tools on a computer, such as "2 coding tools ready". */
export function codingToolsSummary(harnesses: WorkHarness[]): string {
  const ready = harnesses.filter((harness) => harnessMachineStatus(harness).tone === "ok").length;
  if (ready === 0) return "No coding tools ready";
  return ready === 1 ? "1 coding tool ready" : `${ready} coding tools ready`;
}

