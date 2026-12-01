import type { ReactNode } from "react";
import { X } from "lucide-react";
import { describeProblem, hasProblem, isRetryable, plainServiceText, type ProblemAbout } from "./problem";

interface Props {
  /**
   * What went wrong: a caught error, a `retryable(error, retry)`, a `{ message, detail }`, or a
   * sentence the screen wrote itself. Nothing renders for null, undefined, false or "".
   */
  error: unknown;
  /** Fills in "Can't connect to {destination}." and "Can't find this {item}." */
  about?: ProblemAbout;
  /** Shows **Try again**. A `retryable(...)` error supplies this on its own. */
  onRetry?: () => void;
  /** Shows a close button that clears the problem. */
  onDismiss?: () => void;
  /** Extra buttons for another way out, shown after **Try again** (for example a settings link). */
  actions?: ReactNode;
  /** Disables **Try again** while the retry runs. */
  retrying?: boolean;
  /** Extra class for screen-specific spacing. */
  className?: string;
}

/** The one way to show a problem: a plain sentence, **Try again** when it can be retried, and **Details**. */
export default function ProblemMessage({ error, about, onRetry, onDismiss, actions, retrying = false, className }: Props) {
  if (!hasProblem(error)) return null;
  const { message, detail } = describeProblem(error, about);
  const retry = onRetry ?? (isRetryable(error) ? error.retry : undefined);
  return (
    <div className={className ? `problem ${className}` : "problem"} role="alert">
      <p className="problem-message">{message}</p>
      {(retry || actions || onDismiss) && (
        <div className="problem-actions">
          {retry && (
            <button type="button" className="problem-retry" disabled={retrying} onClick={retry}>Try again</button>
          )}
          {actions}
          {onDismiss && (
            <button type="button" className="icon problem-dismiss" aria-label="Close" title="Close" onClick={onDismiss}>
              <X size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      )}
      <ProblemDetails detail={detail} />
    </div>
  );
}

/** The service's own text behind a collapsed **Details**, for status lines that keep their own plain wording. */
export function ProblemDetails({ detail }: { detail?: string | null }) {
  if (!detail) return null;
  return (
    <details className="problem-details">
      <summary>Details</summary>
      <p>{plainServiceText(detail)}</p>
    </details>
  );
}
