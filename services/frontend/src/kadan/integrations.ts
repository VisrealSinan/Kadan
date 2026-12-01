import type { StatusTone } from "./ui";
export interface McpToolSummary {
  name: string;
  description: string;
  read_only: boolean;
  idempotent: boolean;
}

export interface McpServer {
  id: string;
  slug: string;
  name: string;
  preset: "t3_code" | "custom";
  url: string;
  app_url: string | null;
  auth_type: "oauth" | "bearer" | "none";
  has_credentials: boolean;
  enabled: boolean;
  status: "disconnected" | "connected" | "error";
  status_error: string | null;
  pinned_tools: string[];
  tools: McpToolSummary[];
  tools_synced_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface McpConnectResponse {
  server: McpServer;
  authorize_url: string | null;
  manual_callback?: boolean;
}

export const T3_TOOL_GROUPS: { id: string; label: string; tools: string[] }[] = [
  {
    id: "core",
    label: "Tasks and questions (recommended)",
    tools: [
      "t3_project_list",
      "t3_thread_list",
      "t3_thread_search",
      "t3_thread_launch",
      "t3_thread_send",
      "t3_thread_read",
      "t3_thread_interrupt",
      "t3_pending_request",
    ],
  },
  {
    id: "projects",
    label: "New and copied folders",
    tools: ["t3_project_read", "t3_project_create", "t3_project_clone"],
  },
  {
    id: "pull_requests",
    label: "Pull requests and checks",
    tools: ["pull_request_list", "pull_request_read", "pull_request_create", "ci_logs"],
  },
  {
    id: "issues",
    label: "Issues",
    tools: ["list_issues", "read_issue", "create_issue"],
  },
  {
    id: "schedules",
    label: "Scheduled tasks",
    tools: ["list_scheduled_tasks", "schedule_task", "delete_scheduled_task"],
  },
];

export function statusLabel(server: McpServer): string {
  if (!server.enabled) return "Off";
  if (server.status === "connected") return "Connected";
  if (server.status === "error") return "Needs attention";
  return "Not connected";
}

export function statusTone(server: McpServer): StatusTone {
  if (!server.enabled) return "warn";
  if (server.status === "connected") return "ok";
  if (server.status === "error") return "problem";
  return "muted";
}

export function toggleGroupTools(
  currentPinned: string[],
  availableTools: McpToolSummary[],
  groupTools: string[],
  enable: boolean,
): string[] {
  const available = new Set(availableTools.map((t) => t.name));
  const groupSet = new Set(groupTools);
  const kept = currentPinned.filter((name) => !groupSet.has(name));
  if (!enable) return kept;
  for (const name of groupTools) {
    if (available.has(name) && !kept.includes(name)) kept.push(name);
  }
  return kept;
}

/** The groups turned on when someone chooses the recommended setup. */
export const RECOMMENDED_GROUPS = ["core"];

/** The tools pinned by the recommended setup, limited to the ones the plugin offers. */
export function recommendedPinned(availableTools: McpToolSummary[]): string[] {
  const groups = T3_TOOL_GROUPS.filter((group) => RECOMMENDED_GROUPS.includes(group.id));
  return groups.reduce<string[]>((pinned, group) => toggleGroupTools(pinned, availableTools, group.tools, true), []);
}

/** True when exactly the recommended tools are pinned. */
export function usesRecommended(currentPinned: string[], availableTools: McpToolSummary[]): boolean {
  const recommended = recommendedPinned(availableTools);
  return recommended.length === currentPinned.length && recommended.every((name) => currentPinned.includes(name));
}

/** "1 tool", "12 tools". */
export function toolCount(count: number): string {
  return `${count} ${count === 1 ? "tool" : "tools"}`;
}

/** A plain description of a tool. Falls back to its name with the separators turned into spaces. */
export function toolSummary(tool: McpToolSummary): string {
  const description = tool.description.trim();
  if (description) return description;
  const words = tool.name.replace(/[_.-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : tool.name;
}

/** The one main button on a plugin page, or null when it has nothing to do. */
export type PluginMainAction = "sign_in" | "connect" | "open" | null;

export function mainAction(server: McpServer): PluginMainAction {
  if (server.status !== "connected") return server.auth_type === "oauth" ? "sign_in" : "connect";
  return server.app_url ? "open" : null;
}

/** The plain sentence for a plugin that couldn't connect. */
export function connectProblem(server: McpServer): string {
  return server.auth_type === "oauth" ? "Couldn't connect." : `Can't connect to ${server.name}.`;
}

/** The catalog search only shows once there are enough plugins to look through. */
export const SEARCH_MIN_ENTRIES = 7;

export function showSearch(entryCount: number, query: string): boolean {
  return entryCount >= SEARCH_MIN_ENTRIES || query.trim() !== "";
}
