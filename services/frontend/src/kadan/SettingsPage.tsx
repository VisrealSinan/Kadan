import { useCallback, useEffect, useState } from "react";
import {
  ArrowUpRight,
  Folder,
  KeyRound,
  Plus,
  RefreshCw,
  Server,
  Shield,
  ShieldOff,
  Trash2,
  ExternalLink,
} from "lucide-react";
import ComputersSettings, { RemoveFolderDialog } from "./ComputersSettings";
import FolderPickerDialog from "./FolderPickerDialog";
import ProblemMessage, { ProblemDetails } from "./ProblemMessage";
import ProviderIcon from "./ProviderIcon";
import { retryable } from "./problem";
import RemoteAccessSettings from "./RemoteAccessSettings";
import {
  getDesktopWorkComputer,
  pickDesktopFolder,
  updateDesktopWorkComputer,
  type DesktopWorkComputer,
} from "./desktop";
import type { Status } from "./types";
import {
  createWorkProject,
  deleteWorkMachine,
  deleteWorkProject,
  getHarnessSignIn,
  getWorkSettings,
  harnessAuthLabel,
  listWorkHarnesses,
  listWorkMachines,
  listWorkProjects,
  revokeWorkMachine,
  signOutHarness,
  startHarnessSignIn,
  submitHarnessSignIn,
  updateWorkMachine,
  updateWorkSettings,
  type WorkHarness,
  type WorkMachine,
  type WorkPermissionMode,
  type WorkProject,
} from "./work";

interface Props {
  desktopMode: boolean;
  desktopHost?: string;
  status: Status | null;
  focusSection?: "remote-access";
  onBackToGroupChat?: () => void;
  onOpenServerSettings?: () => void;
  onChanged: () => void;
}

export default function SettingsPage({
  desktopMode,
  desktopHost,
  status,
  focusSection,
  onBackToGroupChat,
  onOpenServerSettings,
  onChanged,
}: Props) {
  const [harnesses, setHarnesses] = useState<WorkHarness[]>([]);
  const [projects, setProjects] = useState<WorkProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>("");
  const [expandedSignIn, setExpandedSignIn] = useState<string | null>(null);
  const [signInInputs, setSignInInputs] = useState<Record<string, string>>({});
  const [folderDialogOpen, setFolderDialogOpen] = useState(false);
  const [defaultPermissionMode, setDefaultPermissionMode] =
    useState<WorkPermissionMode>("full_auto");
  const [machines, setMachines] = useState<WorkMachine[]>([]);
  const [desktopComputer, setDesktopComputer] = useState<DesktopWorkComputer | null>(null);
  const [folderDialogMachine, setFolderDialogMachine] = useState<{
    id?: string;
    name?: string;
  }>({});
  const [confirmRemoveFolder, setConfirmRemoveFolder] = useState<WorkProject | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [harnessList, projList, machineList, workSettings, localComp] = await Promise.all([
        listWorkHarnesses(),
        listWorkProjects(),
        listWorkMachines().catch(() => [] as WorkMachine[]),
        getWorkSettings().catch(() => ({
          default_permission_mode: "full_auto" as WorkPermissionMode,
          updated_at: null,
        })),
        desktopMode ? getDesktopWorkComputer() : Promise.resolve(null),
      ]);
      setHarnesses(harnessList);
      setProjects(projList);
      setMachines(machineList);
      setDefaultPermissionMode(workSettings.default_permission_mode);
      setDesktopComputer(localComp);
      setError("");
    } catch (err) {
      setError(retryable(err, () => void refresh()));
    } finally {
      setLoading(false);
    }
  }, [desktopMode]);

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

  async function addFolderPath(path: string, machineId?: string) {
    setBusy(true);
    setError("");
    try {
      await createWorkProject({ root_path: path, machine_id: machineId });
      await refresh();
      onChanged();
    } catch (err) {
      setError(retryable(err, () => void addFolderPath(path, machineId)));
    } finally {
      setBusy(false);
    }
  }

  async function handleAddFolder(targetMachine?: WorkMachine) {
    setError("");
    const isThisDesktop =
      desktopMode &&
      (!targetMachine ||
        !desktopComputer ||
        targetMachine.id === desktopComputer.machine_id);
    if (isThisDesktop) {
      const picked = await pickDesktopFolder();
      if (picked.supported) {
        if (picked.path) {
          await addFolderPath(
            picked.path,
            targetMachine?.id ?? desktopComputer?.machine_id,
          );
        }
        return;
      }
    }
    setFolderDialogMachine({
      id: targetMachine?.id,
      name: targetMachine?.display_name,
    });
    setFolderDialogOpen(true);
  }

  async function handleRenameMachine(machine: WorkMachine, displayName: string) {
    setBusy(true);
    setError("");
    try {
      await updateWorkMachine(machine.id, {
        display_name: displayName,
        expected_version: machine.version,
      });
      await refresh();
      onChanged();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleRevokeMachine(machine: WorkMachine) {
    setBusy(true);
    setError("");
    try {
      await revokeWorkMachine(machine.id);
      await refresh();
      onChanged();
    } catch (err) {
      setError(retryable(err, () => void handleRevokeMachine(machine)));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteMachine(machine: WorkMachine) {
    setBusy(true);
    setError("");
    try {
      await deleteWorkMachine(machine.id);
      await refresh();
      onChanged();
    } catch (err) {
      setError(retryable(err, () => void handleDeleteMachine(machine)));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleBackground(enabled: boolean) {
    setBusy(true);
    setError("");
    try {
      const updated = await updateDesktopWorkComputer({
        keep_available_in_background: enabled,
      });
      setDesktopComputer(updated);
    } catch (err) {
      setError(retryable(err, () => void handleToggleBackground(enabled)));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteProject(project: WorkProject) {
    setBusy(true);
    setError("");
    try {
      await deleteWorkProject(project.id, true);
      await refresh();
      onChanged();
    } catch (err) {
      setError(retryable(err, () => void handleDeleteProject(project)));
    } finally {
      setBusy(false);
    }
  }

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

  const serverDot = !status
    ? ""
    : status.tsuchi.state !== "ready" || status.hikari.state === "unavailable"
      ? "down"
      : status.hikari.state !== "ready"
        ? "warn"
        : "ready";

  return (
    <section className="page settings-page" aria-labelledby="settings-title">
      <div className="page-inner narrow">
        <header className="settings-head">
          <h1 id="settings-title">Settings</h1>
          <button
            className="icon"
            aria-label="Refresh settings"
            title="Refresh"
            onClick={() => void refresh()}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? "spin" : ""} />
          </button>
        </header>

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
                className="work-segmented"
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
                      <span
                        className={`work-pill ${isReady ? "ok" : harness.installed ? "warn" : ""}`}
                      >
                        {harnessAuthLabel(harness.auth, harness.installed)}
                      </span>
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

        <ComputersSettings
          machines={machines}
          projects={projects}
          desktopComputer={desktopComputer}
          busy={busy}
          onRenameMachine={handleRenameMachine}
          onRevokeMachine={handleRevokeMachine}
          onDeleteMachine={handleDeleteMachine}
          onAddFolderForMachine={(machine) => handleAddFolder(machine)}
          onDeleteProject={handleDeleteProject}
          onToggleBackground={handleToggleBackground}
        />

        {machines.length === 0 && (
          <section className="page-card settings-card" aria-labelledby="projects-title">
            <header className="settings-section-head">
              <h2 id="projects-title">Projects</h2>
              <button className="button" disabled={busy} onClick={() => void handleAddFolder()}>
                <Plus size={14} />
                Add folder
              </button>
            </header>

            {projects.length === 0 ? (
              <p className="field-hint">No project folders added yet.</p>
            ) : (
              <ul className="settings-list">
                {projects.map((project) => (
                  <li key={project.id} className="settings-list-item">
                    <div className="settings-row">
                      <div className="settings-project-info">
                        <Folder size={15} />
                        <div className="settings-project-text">
                          <strong>{project.title}</strong>
                          <span className="field-hint">{project.root_path}</span>
                        </div>
                      </div>
                      <button
                        className="icon"
                        aria-label={`Remove ${project.title}`}
                        disabled={busy}
                        onClick={() => setConfirmRemoveFolder(project)}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        <RemoteAccessSettings
          variant="kadan"
          autoFocusSection={focusSection === "remote-access"}
          onBackToGroupChat={onBackToGroupChat}
        />

        <section className="page-card settings-card" aria-labelledby="server-title">
          <header className="settings-section-head">
            <h2 id="server-title">Kadan Server</h2>
          </header>
          {desktopMode && onOpenServerSettings && (
            <div className="settings-row">
              <div className="settings-row-main">
                <span className={`dot ${serverDot}`} aria-hidden="true" />
                <span>Runs on <strong>{desktopHost || "this computer"}</strong></span>
              </div>
              <button className="button" onClick={onOpenServerSettings}>
                <Server size={14} />
                Change
              </button>
            </div>
          )}
          <div className="settings-row">
            <div className="settings-row-main">
              <span>AI models, what your agent remembers, activity and server settings.</span>
            </div>
            <a className="button" href="/server">
              <ExternalLink size={14} />
              Open Kadan Server
            </a>
          </div>
        </section>
      </div>

      {confirmRemoveFolder && (
        <RemoveFolderDialog
          project={confirmRemoveFolder}
          onConfirm={() => handleDeleteProject(confirmRemoveFolder)}
          onClose={() => setConfirmRemoveFolder(null)}
        />
      )}
      {folderDialogOpen && (
        <FolderPickerDialog
          machineId={folderDialogMachine.id}
          machineName={folderDialogMachine.name}
          machines={machines}
          onSelect={(path, targetMachineId) => {
            setFolderDialogOpen(false);
            setFolderDialogMachine({});
            void addFolderPath(path, targetMachineId);
          }}
          onClose={() => {
            setFolderDialogOpen(false);
            setFolderDialogMachine({});
          }}
        />
      )}
    </section>
  );
}
