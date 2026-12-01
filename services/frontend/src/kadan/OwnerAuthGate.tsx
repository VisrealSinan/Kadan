import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "./api";
import {
  AUTH_CHANGED_EVENT,
  AUTH_REQUIRED_EVENT,
  getAuthStatus,
  type OwnerAuthStatus,
} from "./auth";
import OwnerSignIn from "./OwnerSignIn";

type GateState =
  | { kind: "loading" }
  | { kind: "connecting"; detail: string }
  | { kind: "ready"; status: OwnerAuthStatus };

export default function OwnerAuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<GateState>({ kind: "loading" });
  const checkRevision = useRef(0);

  const checkAuth = useCallback(async () => {
    const rev = ++checkRevision.current;
    try {
      const status = await getAuthStatus();
      if (rev !== checkRevision.current) return;
      setState({ kind: "ready", status });
    } catch (err) {
      if (rev !== checkRevision.current) return;
      if (err instanceof ApiError && err.status === 404) {
        // Older backend without owner auth endpoint: do not block the UI.
        setState({
          kind: "ready",
          status: {
            configured: false,
            authenticated: true,
            is_local: true,
            can_setup: false,
            session_id: null,
            password_updated_at: null,
          },
        });
        return;
      }
      setState({
        kind: "connecting",
        detail: (err as Error).message || "",
      });
    }
  }, []);

  useEffect(() => {
    void checkAuth();
  }, [checkAuth]);

  useEffect(() => {
    if (state.kind !== "connecting") return;
    const timer = setTimeout(() => {
      void checkAuth();
    }, 1500);
    return () => clearTimeout(timer);
  }, [state, checkAuth]);

  // Waiting for a Kadan password to be created on the other computer: check by itself.
  const waitingForPassword = state.kind === "ready" && !state.status.authenticated && !state.status.configured;
  useEffect(() => {
    if (!waitingForPassword) return;
    const timer = setInterval(() => {
      void checkAuth();
    }, 4000);
    return () => clearInterval(timer);
  }, [waitingForPassword, checkAuth]);

  useEffect(() => {
    const onAuthEvent = () => {
      void checkAuth();
    };
    window.addEventListener(AUTH_REQUIRED_EVENT, onAuthEvent);
    window.addEventListener(AUTH_CHANGED_EVENT, onAuthEvent);
    return () => {
      window.removeEventListener(AUTH_REQUIRED_EVENT, onAuthEvent);
      window.removeEventListener(AUTH_CHANGED_EVENT, onAuthEvent);
    };
  }, [checkAuth]);

  if (state.kind === "loading") {
    return null;
  }

  if (state.kind === "connecting") {
    return (
      <OwnerSignIn
        mode="connecting"
        detail={state.detail}
        onAuthenticated={(status) => setState({ kind: "ready", status })}
        onRetry={() => void checkAuth()}
      />
    );
  }

  if (!state.status.authenticated) {
    return (
      <OwnerSignIn
        mode={state.status.configured ? "signin" : "not_configured"}
        onAuthenticated={(status) => setState({ kind: "ready", status })}
        onRetry={() => void checkAuth()}
      />
    );
  }

  const sessionKey = state.status.is_local
    ? "local"
    : state.status.session_id || "remote";
  return <div key={sessionKey} className="owner-auth-shell">{children}</div>;
}
