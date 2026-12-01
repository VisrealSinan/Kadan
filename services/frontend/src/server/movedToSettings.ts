import { settingsHash, type SettingsSectionId } from "../kadan/settings/sections";

/**
 * Pages under /server whose controls now live in Settings, by their first path segment.
 * Opening one of these addresses opens the matching Settings section instead. The old
 * Home page ("") only held the agent card, so it opens Your agent.
 */
export const MOVED_TO_SETTINGS: Readonly<Record<string, SettingsSectionId>> = {
  "": "your-agent",
  models: "ai-models",
  activity: "advanced",
  settings: "advanced",
};

/** The Settings section that replaced this /server address, or null when the page still lives here. */
export function movedSection(pathname: string): SettingsSectionId | null {
  const page = pathname.replace(/^\/server\/?/, "").split("/")[0];
  return Object.prototype.hasOwnProperty.call(MOVED_TO_SETTINGS, page) ? MOVED_TO_SETTINGS[page] : null;
}

/** The app address that opens a Settings section. */
export function settingsAddress(id: SettingsSectionId): string {
  return `/${settingsHash(id)}`;
}
