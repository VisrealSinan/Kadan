import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, KeyRound, Laptop, LogOut, ShieldCheck, ShieldOff, Trash2 } from "lucide-react";
import TailscaleSetupSection from "./TailscaleSetupSection";
import {
  changeOwnerPassword,
  deleteOwnerPassword,
  formatSessionWhen,
  getAuthStatus,
  listOwnerSessions,
  logoutOwner,
  revokeAllOwnerSessions,
  revokeOwnerSession,
  setupOwnerPassword,
  type OwnerAuthStatus,
  type OwnerSession,
} from "./auth";

interface Props {
  /** Use Kadan Server card styling when embedded in /server/settings. */
  variant?: "kadan" | "server";
  /** Scroll directly to Remote access when navigated here from Group Chat. */
  autoFocusSection?: boolean;
  /** Return directly to Group Chat's Connect ChatGPT panel after finishing setup. */
  onBackToGroupChat?: () => void;
}

export default function RemoteAccessSettings({
  variant = "kadan",
  autoFocusSection = false,
  onBackToGroupChat,
}: Props) {
  const [status, setStatus] = useState<OwnerAuthStatus | null>(null);
  const [sessions, setSessions] = useState<OwnerSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Setup / change password form state
  const [editingPassword, setEditingPassword] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [revokeOthers, setRevokeOthers] = useState(true);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const setupPasswordInputRef = useRef<HTMLInputElement>(null);
  const sectionRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!autoFocusSection) return;
    sectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [autoFocusSection]);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const nextStatus = await getAuthStatus();
      setStatus(nextStatus);
      if (nextStatus.configured && nextStatus.authenticated) {
        const list = await listOwnerSessions();
        setSessions(list);
      } else {
        setSessions([]);
      }
      setError("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  function resetForm() {
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setRevokeOthers(true);
    setEditingPassword(false);
    setConfirmRemove(false);
  }

  async function handleSetup(event: React.FormEvent) {
    event.preventDefault();
    if (newPassword.length < 8) {
      setError("Use a password that is at least 8 characters long.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const next = await setupOwnerPassword(newPassword);
      setStatus(next);
      resetForm();
      setNotice("Owner password saved. Remote devices now sign in with this password.");
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleChangePassword(event: React.FormEvent) {
    event.preventDefault();
    if (!status) return;
    if (newPassword.length < 8) {
      setError("Use a password that is at least 8 characters long.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!status.is_local && !currentPassword) {
      setError("Enter your current password to change it from a remote device.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const next = await changeOwnerPassword({
        current_password: status.is_local ? undefined : currentPassword,
        new_password: newPassword,
        revoke_other_sessions: revokeOthers,
      });
      setStatus(next);
      resetForm();
      setNotice(
        revokeOthers
          ? "Owner password updated and other devices were signed out."
          : "Owner password updated.",
      );
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleRemovePassword() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await deleteOwnerPassword();
      resetForm();
      setNotice("Owner password removed. Remote devices can no longer sign in until you set a new one.");
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleRevokeSession(session: OwnerSession) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await revokeOwnerSession(session.id);
      if (session.current) {
        await logoutOwner().catch(() => {});
        return;
      }
      setNotice(`Signed out ${session.label}.`);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleRevokeAll(keepCurrent: boolean) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await revokeAllOwnerSessions(keepCurrent);
      if (!keepCurrent && status && !status.is_local) {
        await logoutOwner().catch(() => {});
        return;
      }
      setNotice(
        result.revoked === 0
          ? "No other devices were signed in."
          : `Signed out ${result.revoked} ${result.revoked === 1 ? "device" : "devices"}.`,
      );
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOutHere() {
    setBusy(true);
    setError("");
    try {
      await logoutOwner();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const cardClass = variant === "server" ? "srv-card" : "page-card settings-card";
  const headClass = variant === "server" ? "srv-card-head" : "settings-section-head";
  const otherSessionCount = sessions.filter((s) => !s.current).length;

  return (
    <section
      ref={sectionRef}
      id="remote-access"
      className={cardClass}
      aria-labelledby="remote-access-title"
    >
      <header className={headClass}>
        <div className="remote-access-title-row">
          <h2 id="remote-access-title">Remote access</h2>
          {status && (
            <span className={`work-pill ${status.configured ? "ok" : "warn"}`}>
              {status.configured ? "Protected" : "Not set up"}
            </span>
          )}
        </div>
        {onBackToGroupChat && (
          <button
            type="button"
            className="button remote-access-back"
            onClick={onBackToGroupChat}
          >
            <ArrowLeft size={14} />
            Back to Group Chat
          </button>
        )}
        {variant === "server" && (
          <p>
            Create an owner password to sign in to Kadan from another computer, browser, or
            phone. Using Kadan on this computer stays automatic.
          </p>
        )}
      </header>

      {variant === "kadan" && (
        <p className="field-hint">
          Create an owner password to sign in to Kadan from another computer, browser, or
          phone. Using Kadan on this computer stays automatic.
        </p>
      )}

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="remote-access-notice" role="status">
          {notice}
        </div>
      )}

      {loading && !status ? (
        <p className="field-hint">Checking remote access settings…</p>
      ) : !status ? null : !status.configured ? (
        status.can_setup ? (
          <form className="remote-access-form" onSubmit={(e) => void handleSetup(e)}>
            <label className="remote-access-field">
              <span>New owner password</span>
              <input
                ref={setupPasswordInputRef}
                type="password"
                autoComplete="new-password"
                minLength={8}
                required
                value={newPassword}
                disabled={busy}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="At least 8 characters"
              />
            </label>
            <label className="remote-access-field">
              <span>Confirm password</span>
              <input
                type="password"
                autoComplete="new-password"
                minLength={8}
                required
                value={confirmPassword}
                disabled={busy}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter password"
              />
            </label>
            <div className="remote-access-actions">
              <button
                type="submit"
                className="primary"
                disabled={busy || !newPassword || !confirmPassword}
              >
                <ShieldCheck size={14} />
                {busy ? "Saving…" : "Create owner password"}
              </button>
            </div>
          </form>
        ) : (
          <p className="field-hint">
            Open Kadan on the computer running it to create an owner password.
          </p>
        )
      ) : (
        <div className="remote-access-body">
          <div className="settings-row">
            <div className="settings-row-main">
              <ShieldCheck size={16} aria-hidden="true" />
              <span>
                Owner password is set
                {status.password_updated_at
                  ? ` · updated ${formatSessionWhen(status.password_updated_at)}`
                  : ""}
              </span>
            </div>
            <div className="settings-row-actions">
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => {
                  setEditingPassword((open) => !open);
                  setConfirmRemove(false);
                  setError("");
                  setNotice("");
                }}
              >
                <KeyRound size={14} />
                {editingPassword ? "Cancel" : "Change password"}
              </button>
              {!status.is_local && (
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={() => void handleSignOutHere()}
                >
                  <LogOut size={14} />
                  Sign out
                </button>
              )}
            </div>
          </div>

          {editingPassword && (
            <form
              className="remote-access-form remote-access-subpanel"
              onSubmit={(e) => void handleChangePassword(e)}
            >
              {!status.is_local && (
                <label className="remote-access-field">
                  <span>Current password</span>
                  <input
                    type="password"
                    autoComplete="current-password"
                    required
                    value={currentPassword}
                    disabled={busy}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    placeholder="Enter current password"
                  />
                </label>
              )}
              <label className="remote-access-field">
                <span>New owner password</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  minLength={8}
                  required
                  value={newPassword}
                  disabled={busy}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="At least 8 characters"
                />
              </label>
              <label className="remote-access-field">
                <span>Confirm new password</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  minLength={8}
                  required
                  value={confirmPassword}
                  disabled={busy}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter new password"
                />
              </label>
              <label className="remote-access-checkbox">
                <input
                  type="checkbox"
                  checked={revokeOthers}
                  disabled={busy}
                  onChange={(e) => setRevokeOthers(e.target.checked)}
                />
                <span>Sign out all other devices</span>
              </label>
              <div className="remote-access-actions">
                <button
                  type="submit"
                  className="primary"
                  disabled={busy || !newPassword || !confirmPassword}
                >
                  {busy ? "Saving…" : "Update password"}
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={resetForm}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          <div className="remote-access-sessions">
            <div className="settings-section-head">
              <h3>Signed-in devices</h3>
              {sessions.length > 0 && (
                <button
                  type="button"
                  className="button"
                  disabled={busy || (!status.is_local && otherSessionCount === 0)}
                  onClick={() => void handleRevokeAll(!status.is_local)}
                >
                  <LogOut size={14} />
                  {status.is_local ? "Sign out all devices" : "Sign out other devices"}
                </button>
              )}
            </div>

            {sessions.length === 0 ? (
              <p className="field-hint">No remote devices are signed in right now.</p>
            ) : (
              <ul className="settings-list">
                {sessions.map((session) => (
                  <li key={session.id} className="settings-list-item">
                    <div className="settings-row">
                      <div className="settings-project-info">
                        <Laptop size={15} aria-hidden="true" />
                        <div className="settings-project-text">
                          <div className="remote-access-device-name">
                            <strong>{session.label}</strong>
                            {session.current && (
                              <span className="work-pill ok">This device</span>
                            )}
                          </div>
                          <span className="field-hint">
                            Last active {formatSessionWhen(session.last_used_at)}
                            {session.client_ip ? ` · ${session.client_ip}` : ""}
                          </span>
                        </div>
                      </div>
                      <button
                        type="button"
                        className="button"
                        disabled={busy}
                        onClick={() => void handleRevokeSession(session)}
                      >
                        <Trash2 size={14} />
                        Sign out
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {status.is_local && (
            <div className="remote-access-danger">
              {!confirmRemove ? (
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={() => setConfirmRemove(true)}
                >
                  <ShieldOff size={14} />
                  Disable remote sign-in
                </button>
              ) : (
                <div className="remote-access-subpanel">
                  <p className="field-hint">
                    Removing your owner password signs out every remote device and blocks
                    remote access until you create a new password.
                  </p>
                  <div className="remote-access-actions">
                    <button
                      type="button"
                      className="button danger"
                      disabled={busy}
                      onClick={() => void handleRemovePassword()}
                    >
                      {busy ? "Removing…" : "Remove password"}
                    </button>
                    <button
                      type="button"
                      className="button"
                      disabled={busy}
                      onClick={() => setConfirmRemove(false)}
                    >
                      Keep password
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      {status && (
        <TailscaleSetupSection
          ownerPasswordConfigured={status.configured}
          onBackToGroupChat={onBackToGroupChat}
          onFocusPasswordSetup={() => {
            setupPasswordInputRef.current?.scrollIntoView({
              behavior: "smooth",
              block: "center",
            });
            setupPasswordInputRef.current?.focus();
          }}
        />
      )}
    </section>
  );
}
