import { useEffect, useRef } from "react";

/** Focus and visibility events arrive in bursts; one return reloads once. */
export const RETURN_RELOAD_GAP_MS = 5000;

/**
 * Wraps `reload` so it starts at most once per `gapMs` and never while a previous
 * run is still going. Returns whether this call started a reload.
 */
export function returnReloader(
  reload: () => Promise<unknown> | unknown,
  gapMs = RETURN_RELOAD_GAP_MS,
  now: () => number = () => Date.now(),
): () => boolean {
  let running = false;
  let last = -Infinity;
  return () => {
    if (running || now() - last < gapMs) return false;
    running = true;
    last = now();
    void Promise.resolve()
      .then(reload)
      .catch(() => {})
      .finally(() => { running = false; });
    return true;
  };
}

/** Calls `onReturn` when the window regains focus or the page becomes visible again. */
export function watchReturns(onReturn: () => void): () => void {
  const win = typeof window !== "undefined" && typeof window.addEventListener === "function" ? window : null;
  const doc = typeof document !== "undefined" && typeof document.addEventListener === "function" ? document : null;
  const returned = () => {
    if (doc?.visibilityState === "hidden") return;
    onReturn();
  };
  win?.addEventListener("focus", returned);
  doc?.addEventListener("visibilitychange", returned);
  return () => {
    win?.removeEventListener("focus", returned);
    doc?.removeEventListener("visibilitychange", returned);
  };
}

/** Runs the latest `reload` when the person comes back to Kadan, at most once per return. */
export function useReloadOnReturn(reload: () => Promise<unknown>): void {
  const latest = useRef(reload);
  useEffect(() => { latest.current = reload; });
  useEffect(() => watchReturns(returnReloader(() => latest.current())), []);
}
