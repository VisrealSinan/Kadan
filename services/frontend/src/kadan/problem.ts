/** One plain sentence for the screen, and the original text for **Details**. */
export interface Problem {
  message: string;
  detail?: string;
}

/** Fills in the shared sentences: "Can't connect to {destination}." and "Can't find this {item}." */
export interface ProblemAbout {
  /** Where the request went. Defaults to "Kadan". */
  destination?: string;
  /** The item involved, for example "chat", "task" or "routine". Defaults to "item". */
  item?: string;
}

/** A problem worded by the UI itself, shown exactly as written. */
export class PlainError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "PlainError";
  }
}

/** A failure that can be repeated: `ProblemMessage` shows **Try again** for it. */
export interface Retryable {
  cause: unknown;
  retry: () => void;
}

export function retryable(cause: unknown, retry: () => void): Retryable {
  return { cause, retry };
}

export function isRetryable(value: unknown): value is Retryable {
  return typeof value === "object" && value !== null && "cause" in value
    && typeof (value as Retryable).retry === "function";
}

export const SOMETHING_WENT_WRONG = "Something went wrong.";
export const SIGN_IN_AGAIN = "Sign in again.";
export const KADAN_BUSY = "Kadan is busy. Try again in a moment.";
export const changedElsewhere = (item = "item") => `This ${item} changed somewhere else. Reload it, then try again.`;
export const cantConnect = (destination = "Kadan") => `Can't connect to ${destination}.`;
export const cantFind = (item = "item") => `Can't find this ${item}.`;

interface ErrorLike {
  name: string;
  message: string;
  status?: unknown;
}

// Duck-typed so errors from other realms (tests, workers) are recognised too.
function errorLike(value: unknown): value is ErrorLike {
  return typeof value === "object" && value !== null
    && typeof (value as ErrorLike).name === "string" && typeof (value as ErrorLike).message === "string";
}

const NETWORK_FAILURE = /failed to fetch|networkerror|load failed|network request failed/i;

function sentenceFor(status: number, about: ProblemAbout): string {
  if (status === 0 || status === 502 || status === 504) return cantConnect(about.destination);
  if (status === 401) return SIGN_IN_AGAIN;
  if (status === 404) return cantFind(about.item);
  if (status === 409) return changedElsewhere(about.item);
  if (status === 423 || status === 429 || status === 503) return KADAN_BUSY;
  return SOMETHING_WENT_WRONG;
}

/**
 * Turn anything a screen caught into one plain sentence. The original text stays in `detail`.
 * Strings and `PlainError`s were written by the UI and are shown as they are.
 */
export function describeProblem(value: unknown, about: ProblemAbout = {}): Problem {
  if (isRetryable(value)) return describeProblem(value.cause, about);
  if (typeof value === "string") return { message: value };
  if (errorLike(value)) {
    if (value.name === "PlainError") return { message: value.message };
    if (typeof value.status === "number") {
      const detail = value.status > 0 ? `${value.message} (error ${value.status})` : value.message;
      return { message: sentenceFor(value.status, about), detail };
    }
    if (value.name === "TypeError" && NETWORK_FAILURE.test(value.message)) {
      return { message: cantConnect(about.destination), detail: value.message };
    }
    return { message: SOMETHING_WENT_WRONG, detail: value.message || value.name };
  }
  if (typeof value === "object" && value !== null && typeof (value as Problem).message === "string") {
    const problem = value as Problem;
    return problem.detail ? { message: problem.message, detail: problem.detail } : { message: problem.message };
  }
  return { message: SOMETHING_WENT_WRONG, detail: value == null ? undefined : String(value) };
}

/**
 * Service text still names Kadan's old management pages ("Kadan Server → AI models").
 * Shown under Details, it points at the Settings section that replaced them instead.
 */
export function plainServiceText(text: string): string {
  return text
    .replace(/Kadan Server\s*(?:→|->|under)\s*AI models/g, "Settings › AI models")
    .replace(/AI models in Kadan Server/g, "AI models in Settings")
    .replace(/Kadan Server/g, "Kadan");
}

/** True when there is something to show: not null, undefined, false or "". */
export function hasProblem(value: unknown): boolean {
  return value !== null && value !== undefined && value !== false && value !== "";
}
