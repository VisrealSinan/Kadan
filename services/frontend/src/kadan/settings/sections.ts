import type { Status } from "../types";

/**
 * The Settings sections, in the order the section list shows them. Each id is stable:
 * other screens link straight to a section with it, and `#settings/<id>` opens it from a
 * plain address (the pages under /server use this).
 */
export const SETTINGS_SECTIONS = [
  { id: "your-agent", title: "Your agent" },
  { id: "ai-models", title: "AI models" },
  { id: "coding-tools", title: "Coding tools" },
  { id: "computers", title: "Computers & folders" },
  { id: "remote-access", title: "Access from other devices" },
  { id: "advanced", title: "Advanced" },
] as const;

export type SettingsSectionId = (typeof SETTINGS_SECTIONS)[number]["id"];

export const DEFAULT_SETTINGS_SECTION: SettingsSectionId = "your-agent";

export function isSettingsSectionId(value: unknown): value is SettingsSectionId {
  return SETTINGS_SECTIONS.some((section) => section.id === value);
}

export function settingsSectionTitle(id: SettingsSectionId): string {
  return SETTINGS_SECTIONS.find((section) => section.id === id)?.title ?? "";
}

const HASH_PREFIX = "#settings";

/** The address of a Settings section, for links from outside the app's own navigation. */
export function settingsHash(id?: SettingsSectionId): string {
  return id ? `${HASH_PREFIX}/${id}` : HASH_PREFIX;
}

/**
 * Reads `#settings` or `#settings/<id>`. Returns null when the address is not a Settings
 * link; an unknown section opens Settings at its first section.
 */
export function parseSettingsHash(hash: string): { section: SettingsSectionId } | null {
  if (hash !== HASH_PREFIX && !hash.startsWith(`${HASH_PREFIX}/`)) return null;
  const id = decodeURIComponent(hash.slice(HASH_PREFIX.length + 1));
  return { section: isSettingsSectionId(id) ? id : DEFAULT_SETTINGS_SECTION };
}

/** What the sidebar says under Settings. Null when nothing needs fixing. */
export interface SettingsAttention {
  message: string;
  /** The button that fixes it, when there is one. */
  action?: { label: string; section: SettingsSectionId };
  /** Offer **Try again**, which reloads Kadan's status and your agent. */
  retry?: boolean;
}

export function settingsAttention(status: Status | null): SettingsAttention | null {
  if (!status) return null;
  if (status.tsuchi.state !== "ready") return { message: "Can't connect to Kadan.", retry: true };
  if (status.hikari.state === "ready") return null;
  if (status.hikari.state === "model_required" && status.hikari.download_state === "downloading") {
    return { message: "Chat is getting ready…" };
  }
  return {
    message: "Chat isn't ready yet.",
    action: { label: "Set up chat", section: "ai-models" },
  };
}
