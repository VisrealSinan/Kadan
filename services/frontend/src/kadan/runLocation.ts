import {
  saveDesktopServerConfig,
  testDesktopServerConnection,
  type DesktopServerConfig,
  type SavedServer,
  type ServerTestResult,
} from "./desktop";
import type { Problem } from "./problem";

/* Plain helpers for the "Where should Kadan run?" dialog and the sidebar. */

export const CANT_REACH = "Can't connect to that computer. Make sure Kadan is open there and check the address.";
export const NEED_ADDRESS = "Paste the address from the other computer.";

/** Accepts an address pasted with or without `http://` and without a trailing slash. */
export function normalizeAddress(input: string): string {
  const trimmed = input.trim().replace(/\/+$/, "");
  if (!trimmed) return "";
  return /^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
}

/** The address without `http://`, for naming a computer nobody named. */
export function shortAddress(address: string): string {
  return address.replace(/^https?:\/\//i, "");
}

/** The saved computer for an address, matched however the address was typed. */
export function findSaved(saved: SavedServer[] | undefined, address: string): SavedServer | undefined {
  const wanted = normalizeAddress(address);
  return wanted ? saved?.find((item) => normalizeAddress(item.host) === wanted) : undefined;
}

/** What the sidebar shows for where Kadan runs: "This computer", the other computer's name, or "Another computer". */
export function runLocationLabel(
  config: Pick<DesktopServerConfig, "mode" | "active_host"> & { saved_servers?: SavedServer[] },
): string {
  if (config.mode !== "connect") return "This computer";
  const saved = findSaved(config.saved_servers, config.active_host);
  return saved && saved.label !== shortAddress(saved.host) ? saved.label : "Another computer";
}

/** The saved list after connecting to `address`: a new address is added under `name`. */
export function rememberComputer(saved: SavedServer[], address: string, name: string, id = `srv-${Date.now()}`): SavedServer[] {
  if (findSaved(saved, address)) return saved;
  return [...saved, { id, label: name.trim() || shortAddress(address), host: address }];
}

interface ConnectDeps {
  test: (host: string) => Promise<ServerTestResult>;
  save: (config: DesktopServerConfig) => Promise<DesktopServerConfig>;
}

export type ConnectOutcome = { ok: true; config: DesktopServerConfig } | { ok: false; problem: Problem };

/** Checks the other computer answers, then switches to it. Saving problems are thrown. */
export async function connectToComputer(
  input: string,
  name: string,
  saved: SavedServer[],
  deps: ConnectDeps = { test: testDesktopServerConnection, save: saveDesktopServerConfig },
): Promise<ConnectOutcome> {
  const address = normalizeAddress(input);
  if (!address) return { ok: false, problem: { message: NEED_ADDRESS } };
  const result = await deps.test(address);
  if (!result.ok) return { ok: false, problem: { message: CANT_REACH, detail: result.message } };
  const config = await deps.save({ mode: "connect", active_host: address, saved_servers: rememberComputer(saved, address, name) });
  return { ok: true, config };
}

/** Version and timing from a connection check, shown only under Details. */
export function checkSummary(result: ServerTestResult): string {
  const parts = ["Connection works"];
  if (result.version) parts.push(`version ${result.version}`);
  if (typeof result.latency_ms === "number") parts.push(`${result.latency_ms} ms`);
  return parts.join(" · ");
}
