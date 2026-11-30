import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import Markdown from "../kadan/Markdown";
import type { ConversationSummary, Resource } from "../kadan/types";
import { formatWhen, getJson, kadanPath, sendJson, storagePath, useAction, type Agent } from "./api";
import { buildDeleteMessagePayload } from "./history";

const PAGE = 50;

export default function AgentHistory({ agent }: { agent: Agent }) {
  const [chat, setChat] = useState<Resource | null | undefined>(undefined);
  const [shown, setShown] = useState(PAGE);
  const [error, setError] = useState("");
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [failedMessageId, setFailedMessageId] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const action = useAction();

  useEffect(() => {
    const controller = new AbortController();
    getJson<ConversationSummary[]>(`${kadanPath(agent.key)}/conversations`, controller.signal)
      .then(async (rows) => {
        const latest = [...rows].sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
        const loaded = latest
          ? await getJson<Resource>(`${kadanPath(agent.key)}/resources/${latest.id}`, controller.signal)
          : null;
        if (controller.signal.aborted) return;
        setChat(loaded);
        setError("");
        setConfirmingId(null);
        setFailedMessageId(null);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError((failure as Error).message);
      });
    return () => controller.abort();
  }, [agent.key, refresh]);

  const reload = () => {
    action.setError("");
    setError("");
    setConfirmingId(null);
    setFailedMessageId(null);
    setRefresh((value) => value + 1);
  };

  if (error) {
    return (
      <div className="srv-history-error" role="alert">
        <span className="error">{error}</span>
        <button type="button" className="button" onClick={reload}>Reload</button>
      </div>
    );
  }
  if (chat === undefined) return <p className="srv-loading">Loading chat history…</p>;
  if (!chat) return <p className="srv-empty">You and {agent.name} haven’t chatted yet.</p>;
  const visible = chat.messages.filter((message) => message.role === "user" || message.role === "assistant");
  if (!visible.length) return <p className="srv-empty">No messages in this chat.</p>;

  const deleteMessage = async (messageId: string) => {
    if (action.busy) return;
    const payload = buildDeleteMessagePayload(chat, messageId);
    if (!payload) return;
    setFailedMessageId(messageId);
    const updated = await action.run(() =>
      sendJson<Resource>(`${storagePath(agent.key)}/resources/${chat.id}`, "PUT", payload),
    );
    setConfirmingId(null);
    if (updated) {
      setChat(updated);
      setFailedMessageId(null);
    }
  };

  const messages = visible.slice(-shown);
  const hidden = visible.length - messages.length;
  const showInlineError = Boolean(action.error && failedMessageId && messages.some((message) => message.id === failedMessageId));
  return (
    <div className="srv-stack">
      <p className="field-hint">
        Your chat with {agent.name}. {visible.length} {visible.length === 1 ? "message" : "messages"}. To keep chatting, open the Kadan app.
      </p>
      {action.error && !showInlineError && (
        <div className="srv-history-error" role="alert">
          <span className="error">{action.error}</span>
          <button type="button" className="button" disabled={action.busy} onClick={reload}>Reload</button>
        </div>
      )}
      {hidden > 0 && <button type="button" className="button srv-earlier" onClick={() => setShown((value) => value + PAGE)}>Show {Math.min(PAGE, hidden)} earlier messages</button>}
      <ol className="srv-history">
        {messages.map((message) => (
          <li key={message.id} className={message.role === "user" ? "from-you" : "from-agent"}>
            <header>
              <strong>{message.role === "user" ? "You" : agent.name}</strong>
              <time dateTime={message.created_at}>{formatWhen(message.created_at)}</time>
              {confirmingId === message.id ? (
                <span className="srv-history-confirm">
                  <span className="field-hint">Delete this message?</span>
                  <button type="button" className="button" disabled={action.busy} onClick={() => setConfirmingId(null)}>
                    Cancel
                  </button>
                  <button type="button" className="button danger-button" disabled={action.busy}
                    onClick={() => void deleteMessage(message.id)}>
                    {action.busy ? "Deleting…" : "Delete"}
                  </button>
                </span>
              ) : (
                <button type="button" className="icon" aria-label="Delete message" title="Delete message"
                  disabled={action.busy}
                  onClick={() => {
                    action.setError("");
                    setFailedMessageId(null);
                    setConfirmingId(message.id);
                  }}>
                  <Trash2 size={14} aria-hidden="true" />
                </button>
              )}
            </header>
            <Markdown>{message.content}</Markdown>
            {action.error && failedMessageId === message.id && (
              <div className="srv-history-error" role="alert">
                <span className="error">{action.error}</span>
                <button type="button" className="button" disabled={action.busy} onClick={reload}>Reload</button>
              </div>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
