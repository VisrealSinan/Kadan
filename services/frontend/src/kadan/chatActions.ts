/** Wording and helpers for chat actions shared by agent chat and private chats. */

// The chat menu and its search bar.
export const CHAT_MENU_LABEL = "Chat options";
export const DOWNLOAD_LABEL = "Download chat";
export const DOWNLOAD_FAILED = "Can't download this chat.";
export const NOTHING_YET = "No messages yet";
export const SEARCH_LABEL = "Search this chat";
export const PREVIOUS_MATCH = "Previous match";
export const NEXT_MATCH = "Next match";
export const CLOSE_SEARCH = "Close search";
export const JUMP_TO_LATEST = "Jump to latest";
export const CLOSE_SEARCH_AND_JUMP = "Close search and jump to latest";

/** "Match 2 of 5", "No matches", or nothing before anything is typed. */
export function searchCount(query: string, index: number, total: number): string {
  if (!query) return "";
  if (!total) return "No matches";
  return matchLabel(index, total);
}

/** "Match 2 of 5": the search count and the highlighted message's name. */
export const matchLabel = (index: number, total: number) => `Match ${index + 1} of ${total}`;

// Saving a reply to Space.
export const SAVE_TO_SPACE = "Save to Space";
export const SAVED_TO_SPACE = "Saved to Space";
export const ALREADY_IN_SPACE = "Already saved to Space";
export const SAVE_FAILED = "Can't save this reply to Space.";
export const IN_TRASH = "This reply's page is in Space's Trash.";
export const REPLY_MENU_LABEL = "Reply options";

/** A page title from the reply's first line. */
export function replyTitle(content: string): string {
  return Array.from(content.trim().split("\n")[0].replace(/^#+\s*/, "").trim()).slice(0, 100).join("") || "Saved reply";
}

// A new chat's greeting.
/** Ideas a new chat offers so the person knows what to say first. */
export const CHAT_STARTERS = [
  "What can you help me with?",
  "Help me plan my day.",
  "Tell me something fun.",
] as const;

export const sayHello = (name: string) => `Say hello to ${name}`;
