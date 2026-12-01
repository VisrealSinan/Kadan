import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, KeyRound, Shield, ShieldOff } from "lucide-react";
import ProblemMessage, { ProblemDetails } from "../ProblemMessage";
import ProviderIcon from "../ProviderIcon";
import { retryable } from "../problem";
import { StatusPill } from "../ui";
import {
  getHarnessSignIn,
  getWorkSettings,
  harnessAuthLabel,
  listWorkHarnesses,
  signOutHarness,
  startHarnessSignIn,
  submitHarnessSignIn,
  updateWorkSettings,
  type WorkHarness,
  type WorkPermissionMode,
} from "../work";
import type { SettingsSectionProps } from "./types";

export default function CodingToolsSection({ onChanged }: SettingsSectionProps) {
  const [harnesses, setHarnesses] = useState<WorkHarness[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>("");
  const [expandedSignIn, setExpandedSignIn] = useState<string | null>(null);
  const [signInInputs, setSignInInputs] = useState<Record<string, string>>({});
  const [defaultPermissionMode, setDefaultPermissionMode] =
    useState<WorkPermissionMode>("full_auto");

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [harnessList, workSettings] = await Promise.all([
        listWorkHarnesses(),
        getWorkSettings().catch(() => ({
          default_permission_mode: "full_auto" as WorkPermissionMode,
          updated_at: null,
        })),
      ]);
      setHarnesses(harnessList);
      setDefaultPermissionMode(workSettings.default_permission_mode);
      setError("");
    } catch (err) {
      setError(retryable(err, () => void refresh()));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const waiting = harnesses.filter(
      (h) =>
        h.auth.status === "starting" ||
        h.auth.status === "waiting" ||
        h.auth.status === "verifying",
    );
    if (waiting.length === 0) return;
    const timer = setInterval(() => {
      for (const h of waiting) {
        void getHarnessSignIn(h.id)
          .then((nextAuth) => {
            setHarnesses((prev) =>
              prev.map((item) => (item.id === h.id ? { ...item, auth: nextAuth } : item)),
            );
            if (nextAuth.status === "ready") {
              setExpandedSignIn((cur) => (cur === h.id ? null : cur));
            }
          })
          .catch(() => {});
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [harnesses]);

  async function handleStartSignIn(harness: WorkHarness) {
    setBusy(true);
    setError("");
    setExpandedSignIn(harness.id);
    try {
      const auth = await startHarnessSignIn(harness.id);
      setHarnesses((prev) =>
        prev.map((item) => (item.id === harness.id ? { ...item, auth } : item)),
      );
      if (auth.authorize_url && auth.login_method !== "api_key") {
        window.open(auth.authorize_url, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      setError(retryable(err, () => void handleStartSignIn(harness)));
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmitSignIn(harness: WorkHarness) {
    const value = (signInInputs[harness.id] ?? "").trim();
    if (!value) return;
    setBusy(true);
    setError("");
    try {
      const auth = await submitHarnessSignIn(
        harness.id,
        harness.auth.login_method === "oauth_code" ? { code: value } : { credential: value },
      );
      setSignInInputs((prev) => ({ ...prev, [harness.id]: "" }));
      setHarnesses((prev) =>
        prev.map((item) => (item.id === harness.id ? { ...item, auth } : item)),
      );
      if (auth.status === "ready") {
        setExpandedSignIn(null);
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut(harness: WorkHarness) {
    setBusy(true);
    setError("");
    try {
      const auth = await signOutHarness(harness.id);
      setHarnesses((prev) =>
        prev.map((item) => (item.id === harness.id ? { ...item, auth } : item)),
      );
    } catch (err) {
      setError(retryable(err, () => void handleSignOut(harness)));
    } finally {
      setBusy(false);
    }
  }

  async function handleDefaultPermissionModeChange(mode: WorkPermissionMode) {
    if (mode === defaultPermissionMode) return;
    setBusy(true);
    setError("");
    try {
      const updated = await updateWorkSettings({ default_permission_mode: mode });
      setDefaultPermissionMode(updated.default_permission_mode);
      onChanged();
    } catch (err) {
      setError(retryable(err, () => void handleDefaultPermissionModeChange(mode)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <ProblemMessage error={error} onDismiss={() => setError("")} />

      <section className="page-card settings-card" aria-labelledby="assistants-title">
        <header className="settings-section-head">
          <h2 id="assistants-title">Coding assistants</h2>
        </header>

        <div className="settings-default-access">
          <div className="settings-row">
            <div className="settings-setting-text">
              <strong>Default access</strong>
              <span className="field-hint">
                Choose whether new coding threads run actions directly or ask before risky steps.
              </span>
            </div>
            <div
              className="choice"
              role="group"
              aria-label="Default access mode"
            >
              <button
                type="button"
                className={defaultPermissionMode === "full_auto" ? "selected" : ""}
                aria-pressed={defaultPermissionMode === "full_auto"}
                disabled={busy}
                onClick={() => void handleDefaultPermissionModeChange("full_auto")}
              >
                <ShieldOff size={14} />
                Full access
              </button>
              <button
                type="button"
                className={defaultPermissionMode === "ask" ? "selected" : ""}
                aria-pressed={defaultPermissionMode === "ask"}
                disabled={busy}
                onClick={() => void handleDefaultPermissionModeChange("ask")}
              >
                <Shield size={14} />
                Supervised
              </button>
            </div>
          </div>
        </div>

        <ul className="settings-list">
          {harnesses.map((harness) => {
            const isReady = harness.auth.status === "ready";
            const isLocal = harness.auth.login_method === "local";
            const isWaiting =
              harness.auth.status === "starting" ||
              harness.auth.status === "waiting" ||
              harness.auth.status === "verifying";
            const showSignInFlow =
              !isReady &&
              !isLocal &&
              harness.installed &&
              (expandedSignIn === harness.id || isWaiting);
            const needsInput =
              harness.auth.needs_code ||
              harness.auth.login_method === "api_key" ||
              harness.auth.login_method === "oauth_code";

            return (
              <li key={harness.id} className="settings-list-item">
                <div className="settings-row">
                  <div className="settings-row-main">
                    <ProviderIcon harness={harness.id} size={18} />
                    <strong>{harness.display_name}</strong>
                    <StatusPill tone={isReady ? "ok" : harness.installed ? "warn" : "muted"}>
                      {harnessAuthLabel(harness.auth, harness.installed)}
                    </StatusPill>
                  </div>

                  <div className="settings-row-actions">
                    {isLocal ? (
                      !isReady && (
                        <button
                          className="button"
                          disabled={busy || loading}
                          onClick={() => void refresh()}
                        >
                          Check
                        </button>
                      )
                    ) : isReady ? (
                      <button
                        className="button"
                        disabled={busy}
                        onClick={() => void handleSignOut(harness)}
                      >
                        Sign out
                      </button>
                    ) : (
                      <button
                        className="button"
                        disabled={busy || !harness.installed}
                        onClick={() => void handleStartSignIn(harness)}
                      >
                        {isWaiting ? "Retry" : "Sign in"}
                      </button>
                    )}
                  </div>
                </div>

                {isLocal && !isReady && harness.auth.message && (
                  <div className="field-hint settings-row-note">
                    <ProblemDetails detail={harness.auth.message} />
                  </div>
                )}

                {showSignInFlow && (
                  <div className="settings-signin-inline">
                    {harness.auth.authorize_url && (
                      <div className="work-auth-box">
                        <a
                          className="button"
                          href={harness.auth.authorize_url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Open sign-in
                          <ArrowUpRight size={14} />
                        </a>
                        {harness.auth.user_code && (
                          <div className="work-device-code">
                            <span>Code:</span>
                            <code>{harness.auth.user_code}</code>
                          </div>
                        )}
                      </div>
                    )}
                    {needsInput && (
                      <div className="work-auth-submit">
                        <input
                          type={harness.auth.login_method === "api_key" ? "password" : "text"}
                          value={signInInputs[harness.id] ?? ""}
                          onChange={(e) =>
                            setSignInInputs((prev) => ({
                              ...prev,
                              [harness.id]: e.target.value,
                            }))
                          }
                          placeholder={
                            harness.auth.login_method === "oauth_code"
                              ? "Paste sign-in code"
                              : "Paste access key"
                          }
                          disabled={busy}
                        />
                        <button
                          className="primary"
                          disabled={busy || !(signInInputs[harness.id] ?? "").trim()}
                          onClick={() => void handleSubmitSignIn(harness)}
                        >
                          <KeyRound size={14} />
                          Connect
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </section>
    </>
  );
}
