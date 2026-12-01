import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Globe,
  Lock,
  LogIn,
  PowerOff,
  RefreshCw,
} from "lucide-react";
import {
  activeRemoteAddress,
  deriveTailscaleSetupSteps,
  getRemoteAccessStatus,
  remoteAccessOverallBadge,
  setTailscaleSharing,
  startTailscaleLogin,
  type RemoteAccessStatus,
  type TailscaleActivationKind,
  type TailscaleSharingMode,
} from "./remoteAccess";
import ProblemMessage, { ProblemDetails } from "./ProblemMessage";
import { retryable } from "./problem";

interface Props {
  ownerPasswordConfigured: boolean;
  onFocusPasswordSetup?: () => void;
  onBackToGroupChat?: () => void;
}

export default function TailscaleSetupSection({
  ownerPasswordConfigured,
  onFocusPasswordSetup,
  onBackToGroupChat,
}: Props) {
  const [remoteStatus, setRemoteStatus] = useState<RemoteAccessStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyMode, setBusyMode] = useState<"login" | TailscaleSharingMode | null>(null);
  const [error, setError] = useState<unknown>("");
  const [notice, setNotice] = useState("");
  const [authUrl, setAuthUrl] = useState<string | null>(null);
  const [waitingForSignIn, setWaitingForSignIn] = useState(false);
  const [activation, setActivation] = useState<{
    url: string;
    kind: TailscaleActivationKind | null;
    retryMode: TailscaleSharingMode | null;
    message: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);
  const activeRef = useRef(true);

  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const next = await getRemoteAccessStatus();
      if (!activeRef.current) return;
      setRemoteStatus(next);
      setError("");
      if (next.tailscale.state === "connected") {
        setWaitingForSignIn(false);
        setAuthUrl(null);
      } else if (next.tailscale.auth_url) {
        setAuthUrl(next.tailscale.auth_url);
      }
      if (
        next.tailscale.state === "connected" &&
        (next.tailscale.funnel_enabled || next.tailscale.serve_enabled)
      ) {
        setActivation(null);
      }
    } catch (err) {
      if (activeRef.current && !silent) {
        setError(retryable(err, () => void refresh(false)));
      }
    } finally {
      if (activeRef.current && !silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    activeRef.current = true;
    void refresh(false);
    return () => {
      activeRef.current = false;
    };
  }, [refresh, ownerPasswordConfigured]);

  useEffect(() => {
    const shouldPoll =
      waitingForSignIn || remoteStatus?.tailscale.state === "starting";
    if (!shouldPoll) return;
    const timer = setInterval(() => {
      void refresh(true);
    }, 2500);
    return () => clearInterval(timer);
  }, [waitingForSignIn, remoteStatus?.tailscale.state, refresh]);

  async function handleStartSignIn() {
    setBusyMode("login");
    setError("");
    setNotice("");
    setActivation(null);
    try {
      const result = await startTailscaleLogin();
      if (!activeRef.current) return;
      setRemoteStatus(result.status);
      if (result.auth_url) {
        setAuthUrl(result.auth_url);
        setWaitingForSignIn(true);
        setNotice("Finish signing in to Tailscale in your browser.");
        window.open(result.auth_url, "_blank", "noopener,noreferrer");
      } else if (result.ok) {
        setWaitingForSignIn(false);
        setAuthUrl(null);
        setNotice("Tailscale is connected.");
      } else {
        setError(retryable({ message: "Something went wrong.", detail: result.message }, () => void handleStartSignIn()));
        if (result.activation_url) {
          setActivation({
            url: result.activation_url,
            kind: result.activation_kind,
            retryMode: null,
            message: result.message,
          });
        }
      }
    } catch (err) {
      if (activeRef.current) setError(retryable(err, () => void handleStartSignIn()));
    } finally {
      if (activeRef.current) setBusyMode(null);
    }
  }

  async function handleSetSharing(mode: TailscaleSharingMode) {
    setBusyMode(mode);
    setError("");
    setNotice("");
    setActivation(null);
    try {
      const result = await setTailscaleSharing(mode);
      if (!activeRef.current) return;
      setRemoteStatus(result.status);
      if (result.ok) {
        setNotice(
          mode === "tailnet"
            ? "Private access is on."
            : mode === "funnel"
              ? "Public link is on."
              : "Tailscale sharing is off.",
        );
      } else if (result.activation_url) {
        setActivation({
          url: result.activation_url,
          kind: result.activation_kind,
          retryMode: mode,
          message: result.message,
        });
      } else {
        setError(retryable({ message: "Something went wrong.", detail: result.message }, () => void handleSetSharing(mode)));
      }
    } catch (err) {
      if (activeRef.current) setError(retryable(err, () => void handleSetSharing(mode)));
    } finally {
      if (activeRef.current) setBusyMode(null);
    }
  }

  async function handleCopyAddress(address: string) {
    try {
      await navigator.clipboard.writeText(address);
      setCopied(true);
      setTimeout(() => {
        if (activeRef.current) setCopied(false);
      }, 2000);
    } catch {
      setError("Could not copy to clipboard. Select and copy the address manually.");
    }
  }

  const badge = remoteStatus ? remoteAccessOverallBadge(remoteStatus) : null;
  const steps = remoteStatus ? deriveTailscaleSetupSteps(remoteStatus) : [];
  const liveAddress = remoteStatus ? activeRemoteAddress(remoteStatus) : null;
  const ts = remoteStatus?.tailscale ?? null;
  const canManage = remoteStatus?.can_manage ?? false;
  const effectiveAuthUrl = authUrl || ts?.auth_url || null;
  const busy = busyMode !== null;

  return (
    <div className="tailscale-setup" aria-labelledby="tailscale-setup-title">
      <div className="settings-section-head">
        <div className="remote-access-title-row">
          <h3 id="tailscale-setup-title">Access from other devices & external apps</h3>
          {badge && (
            <span className={`work-pill ${badge.tone}`}>{badge.label}</span>
          )}
        </div>
        <button
          type="button"
          className="button"
          disabled={loading || busy}
          onClick={() => void refresh(false)}
        >
          <RefreshCw size={14} className={loading ? "spin" : ""} />
          Check again
        </button>
      </div>

      <p className="field-hint">
        Tailscale is a free app that gives this computer a secure HTTPS address so your own
        devices and external apps like ChatGPT can reach Kadan without router setup.
      </p>

      <ProblemMessage error={error} />
      {notice && (
        <div className="remote-access-notice" role="status">
          {notice}
        </div>
      )}

      {activation && (
        <div className="tailscale-activation-box" role="status">
          <div className="tailscale-activation-head">
            <AlertTriangle size={16} aria-hidden="true" />
            <strong>One-time step in Tailscale</strong>
          </div>
          <p className="field-hint">
            {activation.retryMode
              ? "Finish this step in your Tailscale account, then try again."
              : "Finish this step in your Tailscale account, then check again."}
          </p>
          <ProblemDetails detail={activation.message} />
          <div className="remote-access-actions">
            <a
              className="button primary"
              href={activation.url}
              target="_blank"
              rel="noreferrer"
            >
              {activation.kind === "funnel"
                ? "Turn on public sharing in Tailscale"
                : activation.kind === "https"
                  ? "Turn on HTTPS in Tailscale"
                  : "Open Tailscale settings"}
              <ArrowUpRight size={14} />
            </a>
            {activation.retryMode ? (
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => void handleSetSharing(activation.retryMode!)}
              >
                Try again
              </button>
            ) : (
              <button
                type="button"
                className="button"
                disabled={busy || loading}
                onClick={() => void refresh(false)}
              >
                Check again
              </button>
            )}
          </div>
        </div>
      )}

      {loading && !remoteStatus ? (
        <p className="field-hint">Checking Tailscale on this computer…</p>
      ) : !remoteStatus || !ts ? null : (
        <>
          {liveAddress && (
            <div className="tailscale-address-card">
              <div className="tailscale-address-head">
                <strong>Your Kadan address</strong>
                <span className="work-pill ok">
                  {ts.funnel_enabled
                    ? "Private + Public Group Chat link"
                    : ts.serve_enabled
                      ? "Private Tailnet only"
                      : "Saved address"}
                </span>
              </div>
              <div className="gc-copy-row">
                <code>{liveAddress}</code>
                <button
                  type="button"
                  className="icon"
                  aria-label="Copy Kadan address"
                  onClick={() => void handleCopyAddress(liveAddress)}
                >
                  {copied ? <Check size={14} /> : <Copy size={14} />}
                </button>
              </div>
              <p className="field-hint">
                {ts.funnel_enabled
                  ? "Open this address on your own Tailscale devices to use Kadan with your password. External apps like ChatGPT can only reach Group Chat — and Group Chat fills this address in automatically."
                  : "Paste this address in Kadan on another computer, or open it in a browser on any device signed into your Tailscale account."}
              </p>
              {ts.funnel_enabled && remoteStatus.owner_password_configured && onBackToGroupChat && (
                <div className="remote-access-actions">
                  <button
                    type="button"
                    className="primary"
                    onClick={onBackToGroupChat}
                  >
                    <ArrowLeft size={14} />
                    Back to Group Chat to download plugin
                  </button>
                </div>
              )}
            </div>
          )}

          {!canManage && (
            <p className="field-hint">
              Tailscale sharing can only be set up or changed on the computer hosting Kadan.
            </p>
          )}

          <ol className="tailscale-steps">
            {steps.map((step, index) => (
              <li
                key={step.id}
                className={`tailscale-step is-${step.state}`}
              >
                <div className="tailscale-step-marker" aria-hidden="true">
                  {step.state === "done" ? (
                    <CheckCircle2 size={18} />
                  ) : step.state === "warning" ? (
                    <AlertTriangle size={18} />
                  ) : (
                    <span>{index + 1}</span>
                  )}
                </div>
                <div className="tailscale-step-body">
                  <div className="tailscale-step-title">
                    <strong>{step.title}</strong>
                  </div>
                  <p className="field-hint">{step.detail}</p>
                  <ProblemDetails detail={step.problemDetail} />

                  {step.id === "password" &&
                    !remoteStatus.owner_password_configured &&
                    canManage &&
                    onFocusPasswordSetup && (
                      <div className="remote-access-actions">
                        <button
                          type="button"
                          className="button"
                          onClick={onFocusPasswordSetup}
                        >
                          Go to password setup
                        </button>
                      </div>
                    )}

                  {step.id === "install" && !ts.installed && canManage && (
                    <div className="remote-access-actions">
                      <a
                        className="button primary"
                        href={ts.download_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <Download size={14} />
                        Download Tailscale
                        <ArrowUpRight size={14} />
                      </a>
                      <button
                        type="button"
                        className="button"
                        disabled={loading || busy}
                        onClick={() => void refresh(false)}
                      >
                        Check again
                      </button>
                    </div>
                  )}

                  {step.id === "signin" &&
                    ts.installed &&
                    ts.state !== "connected" &&
                    canManage && (
                      <div className="tailscale-step-controls">
                        <div className="remote-access-actions">
                          {ts.state === "service_stopped" ? (
                            <button
                              type="button"
                              className="button"
                              disabled={loading || busy}
                              onClick={() => void refresh(false)}
                            >
                              Check again
                            </button>
                          ) : ts.state === "needs_approval" ? (
                            <>
                              {ts.activation_url && (
                                <a
                                  className="button primary"
                                  href={ts.activation_url}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  Open Tailscale approval
                                  <ArrowUpRight size={14} />
                                </a>
                              )}
                              <button
                                type="button"
                                className="button"
                                disabled={loading || busy}
                                onClick={() => void refresh(false)}
                              >
                                Check again
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="primary"
                              disabled={busy}
                              onClick={() => void handleStartSignIn()}
                            >
                              <LogIn size={14} />
                              {busyMode === "login"
                                ? "Opening Tailscale…"
                                : ts.state === "stopped"
                                  ? "Connect Tailscale"
                                  : waitingForSignIn
                                    ? "Get new sign-in link"
                                    : "Sign in to Tailscale"}
                            </button>
                          )}

                          {effectiveAuthUrl && (
                            <a
                              className="button"
                              href={effectiveAuthUrl}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Open sign-in link
                              <ArrowUpRight size={14} />
                            </a>
                          )}
                        </div>
                        {waitingForSignIn && (
                          <p className="field-hint">
                            Waiting for you to finish signing in in your browser…
                          </p>
                        )}
                      </div>
                    )}

                  {step.id === "sharing" && ts.state === "connected" && canManage && (
                    <div className="tailscale-mode-grid">
                      <div
                        className={`tailscale-mode-card${
                          ts.sharing_mode === "tailnet" ? " is-active" : ""
                        }`}
                      >
                        <div className="tailscale-mode-head">
                          <Lock size={15} aria-hidden="true" />
                          <strong>Private access (your devices)</strong>
                          {ts.sharing_mode === "tailnet" && (
                            <span className="work-pill ok">Active</span>
                          )}
                        </div>
                        <p className="field-hint">
                          Your phone and other computers signed into your Tailscale account can
                          open Kadan with your password. Nothing is open to the public internet.
                        </p>
                        <div className="remote-access-actions">
                          <button
                            type="button"
                            className={
                              ts.sharing_mode === "tailnet" ? "button" : "primary"
                            }
                            disabled={
                              busy ||
                              !remoteStatus.owner_password_configured ||
                              ts.sharing_mode === "tailnet"
                            }
                            onClick={() => void handleSetSharing("tailnet")}
                          >
                            {busyMode === "tailnet"
                              ? "Updating…"
                              : ts.sharing_mode === "tailnet"
                                ? "Private access is on"
                                : ts.sharing_mode === "funnel"
                                  ? "Switch to private only"
                                  : "Turn on private access"}
                          </button>
                        </div>
                      </div>

                      <div
                        className={`tailscale-mode-card${
                          ts.sharing_mode === "funnel" ? " is-active" : ""
                        }`}
                      >
                        <div className="tailscale-mode-head">
                          <Globe size={15} aria-hidden="true" />
                          <strong>Public link for external apps</strong>
                          {ts.sharing_mode === "funnel" && (
                            <span className="work-pill ok">Active</span>
                          )}
                        </div>
                        <p className="field-hint">
                          Lets cloud apps like ChatGPT connect to Group Chat safely while
                          keeping your chats, files, and settings private to your own Tailscale
                          devices.
                        </p>
                        <div className="remote-access-actions">
                          <button
                            type="button"
                            className={
                              ts.sharing_mode === "funnel" ? "button" : "primary"
                            }
                            disabled={
                              busy ||
                              !remoteStatus.owner_password_configured ||
                              ts.sharing_mode === "funnel"
                            }
                            onClick={() => void handleSetSharing("funnel")}
                          >
                            {busyMode === "funnel"
                              ? "Turning on…"
                              : ts.sharing_mode === "funnel"
                                ? "Public link is on"
                                : "Turn on public link"}
                          </button>
                        </div>
                      </div>

                      {ts.sharing_mode !== "off" && (
                        <div className="remote-access-actions">
                          <button
                            type="button"
                            className="button"
                            disabled={busy}
                            onClick={() => void handleSetSharing("off")}
                          >
                            <PowerOff size={14} />
                            {busyMode === "off"
                              ? "Turning off…"
                              : "Turn off Tailscale sharing"}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  );
}
