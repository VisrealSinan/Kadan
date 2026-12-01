import { useRef, useState } from "react";
import ActionMenu from "./ActionMenu";
import { agentPath, api } from "./api";
import { ALREADY_IN_SPACE, IN_TRASH, REPLY_MENU_LABEL, replyTitle, SAVE_FAILED, SAVE_TO_SPACE, SAVED_TO_SPACE } from "./chatActions";
import ProblemMessage from "./ProblemMessage";
import { isRetryable, PlainError, retryable } from "./problem";
import type { Message, Resource } from "./types";

/** A page this much older than the click was saved before, so Undo must not remove it. */
const SAVED_BEFORE_MS = 60_000;

type Saved = { page: Resource; undoable: boolean };

/** The reply's "…" menu. Save to Space takes one click and confirms with Open and Undo. */
export default function SaveChatResult({ agentKey, conversationId, message, disabled, onOpenSpace }: {
  agentKey: string;
  conversationId: string;
  message: Message;
  disabled: boolean;
  /** Opens Space; with an id, opens that saved page in it. */
  onOpenSpace?: (itemId?: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [error, setError] = useState<unknown>("");
  /** The page Undo moved to Trash, so saving again brings it back. */
  const [trashed, setTrashed] = useState("");
  const locked = useRef(false);
  const space = `${agentPath(agentKey)}/space/items`;

  async function run(action: () => Promise<void>) {
    if (locked.current || disabled) return;
    locked.current = true;
    setBusy(true);
    setError("");
    try { await action(); }
    finally { locked.current = false; setBusy(false); }
  }

  const save = () => run(async () => {
    const started = Date.now();
    try {
      if (trashed) {
        await api<Resource>(`${space}/${encodeURIComponent(trashed)}/restore`, {}, "POST");
        setTrashed("");
      }
      const page = await api<Resource>(
        `${agentPath(agentKey)}/conversations/${conversationId}/messages/${message.id}/document`,
        { title: replyTitle(message.content) },
      );
      const created = Date.parse(page.created_at);
      setSaved({ page, undoable: Boolean(trashed) || !(created < started - SAVED_BEFORE_MS) });
    } catch (e) {
      const status = (e as { status?: unknown })?.status;
      setError(status === 409
        ? { message: IN_TRASH }
        : retryable(new PlainError(SAVE_FAILED), () => void save()));
    }
  });

  const undo = () => run(async () => {
    if (!saved) return;
    try {
      await api<void>(`${space}/${encodeURIComponent(saved.page.id)}`, undefined, "DELETE");
      setTrashed(saved.page.id);
      setSaved(null);
    } catch (e) {
      setError(retryable(e, () => void undo()));
    }
  });

  const openSpace = onOpenSpace && saved &&
    <button type="button" className="text-link" onClick={() => onOpenSpace(saved.page.id)}>Open</button>;
  return (
    <div className="reply-actions">
      {saved ? (
        <p className="reply-saved" role="status">
          {saved.undoable ? SAVED_TO_SPACE : ALREADY_IN_SPACE}
          {openSpace}
          {saved.undoable && <button type="button" className="text-link" disabled={busy || disabled} onClick={() => void undo()}>Undo</button>}
        </p>
      ) : busy ? (
        <p className="reply-saved" role="status">Saving…</p>
      ) : (
        <ActionMenu label={REPLY_MENU_LABEL} className="reply-menu" items={[
          { label: SAVE_TO_SPACE, disabled, onSelect: () => void save() },
        ]} />
      )}
      <ProblemMessage error={error} onDismiss={() => setError("")}
        actions={Boolean(error) && !isRetryable(error) && onOpenSpace &&
          <button type="button" onClick={() => onOpenSpace()}>Open Space</button>} />
    </div>
  );
}
