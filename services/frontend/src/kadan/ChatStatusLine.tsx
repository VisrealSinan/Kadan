import type { ReactNode } from "react";
import { CHAT_FIX_LABEL, type ChatStatus } from "./agentRuns";
import { ProblemDetails } from "./ProblemMessage";

/** The chat's one status line, shown in the composer's `status` slot. */
export default function ChatStatusLine({ status, onFix, action }: {
  status: ChatStatus | null | undefined;
  /** Opens the fix named by `status.fix`. */
  onFix?: () => void;
  /** Another button for this status, such as stopping a picture. */
  action?: ReactNode;
}) {
  if (!status) return null;
  return (
    <div className={`composer-status chat-status ${status.tone}`} role="status">
      <span className={`dot ${status.tone}`} aria-hidden="true" />
      <span>{status.text}</span>
      {status.fix && onFix && <button type="button" onClick={onFix}>{CHAT_FIX_LABEL[status.fix]}</button>}
      {action}
      <ProblemDetails detail={status.detail} />
    </div>
  );
}
