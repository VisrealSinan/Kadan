import { useMemo, useState } from "react";
import {
  Check,
  Folder,
  FolderPlus,
  Laptop,
  Monitor,
  Pencil,
  ShieldAlert,
  Trash2,
  Unlink,
  X,
} from "lucide-react";
import ConfirmDialog from "./ConfirmDialog";
import ProviderIcon from "./ProviderIcon";
import type { DesktopWorkComputer } from "./desktop";
import {
  formatMachineOs,
  harnessMachineStatus,
  type WorkMachine,
  type WorkProject,
} from "./work";

interface Props {
  machines: WorkMachine[];
  projects: WorkProject[];
  desktopComputer: DesktopWorkComputer | null;
  busy: boolean;
  onRenameMachine: (machine: WorkMachine, displayName: string) => Promise<void>;
  onRevokeMachine: (machine: WorkMachine) => Promise<void>;
  onDeleteMachine: (machine: WorkMachine) => Promise<void>;
  onAddFolderForMachine: (machine: WorkMachine) => Promise<void>;
  onDeleteProject: (project: WorkProject) => Promise<void>;
  onToggleBackground: (enabled: boolean) => Promise<void>;
}

/** Asks before a folder and its saved tasks are removed from Kadan. Shared with Settings. */
export function RemoveFolderDialog({ project, onConfirm, onClose }: {
  project: WorkProject;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}) {
  return (
    <ConfirmDialog
      title={`Remove "${project.title}"?`}
      message="Its tasks are deleted from Kadan. The folder and its files stay. This can't be undone."
      confirm="Remove"
      onConfirm={onConfirm}
      onClose={onClose}
    />
  );
}

export default function ComputersSettings({
  machines,
  projects,
  desktopComputer,
  busy,
  onRenameMachine,
  onRevokeMachine,
  onDeleteMachine,
  onAddFolderForMachine,
  onDeleteProject,
  onToggleBackground,
}: Props) {
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [confirmRemove, setConfirmRemove] = useState<WorkMachine | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState<WorkMachine | null>(null);
  const [confirmRemoveFolder, setConfirmRemoveFolder] = useState<WorkProject | null>(null);

  const sortedMachines = useMemo(
    () =>
      [...machines].sort((a, b) => {
        if (a.role !== b.role) return a.role === "host" ? -1 : 1;
        if (a.online !== b.online) return a.online ? -1 : 1;
        return a.display_name.localeCompare(b.display_name);
      }),
    [machines],
  );

  const projectsByMachine = useMemo(() => {
    const map = new Map<string, WorkProject[]>();
    for (const project of projects) {
      if (!project.machine_id) continue;
      const list = map.get(project.machine_id) ?? [];
      list.push(project);
      map.set(project.machine_id, list);
    }
    return map;
  }, [projects]);

  async function submitRename(machine: WorkMachine) {
    const trimmed = renameDraft.trim();
    if (!trimmed || trimmed === machine.display_name) {
      setRenamingId(null);
      return;
    }
    await onRenameMachine(machine, trimmed);
    setRenamingId(null);
  }

  return (
    <section className="page-card settings-card" aria-labelledby="computers-title">
      <header className="settings-section-head">
        <div>
          <h2 id="computers-title">Computers</h2>
          <p className="field-hint">
            Run coding threads and browse folders on any online computer connected to Kadan.
          </p>
        </div>
      </header>

      {desktopComputer?.auth_revoked && (
        <div className="banner" role="alert">
          <ShieldAlert size={15} aria-hidden="true" />
          <span>
            This computer’s access was revoked. Sign in again to reconnect it for Work.
          </span>
        </div>
      )}

      {sortedMachines.length === 0 ? (
        <p className="field-hint">
          No computers registered yet. Open Kadan Desktop on this computer or another computer to
          make it available for Work.
        </p>
      ) : (
        <ul className="settings-list computers-list">
          {sortedMachines.map((machine) => {
            const isThisComputer = desktopComputer?.machine_id === machine.id;
            const machineProjects = projectsByMachine.get(machine.id) ?? [];
            const isRenaming = renamingId === machine.id;
            const showBackgroundToggle =
              isThisComputer && desktopComputer?.role === "remote";

            return (
              <li key={machine.id} className="settings-list-item computer-card">
                <div className="settings-row computer-card-head">
                  <div className="settings-row-main computer-card-identity">
                    {machine.role === "host" ? (
                      <Monitor size={17} aria-hidden="true" />
                    ) : (
                      <Laptop size={17} aria-hidden="true" />
                    )}
                    {isRenaming ? (
                      <form
                        className="computer-rename-form"
                        onSubmit={(e) => {
                          e.preventDefault();
                          void submitRename(machine);
                        }}
                      >
                        <input
                          type="text"
                          value={renameDraft}
                          aria-label="Computer name"
                          autoFocus
                          maxLength={120}
                          disabled={busy}
                          onChange={(e) => setRenameDraft(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Escape") setRenamingId(null);
                          }}
                        />
                        <button
                          type="submit"
                          className="icon"
                          aria-label="Save name"
                          disabled={busy || !renameDraft.trim()}
                        >
                          <Check size={14} />
                        </button>
                        <button
                          type="button"
                          className="icon"
                          aria-label="Cancel rename"
                          disabled={busy}
                          onClick={() => setRenamingId(null)}
                        >
                          <X size={14} />
                        </button>
                      </form>
                    ) : (
                      <>
                        <strong>{machine.display_name}</strong>
                        <span className={`work-pill ${machine.online ? "ok" : ""}`}>
                          {machine.online ? "Online" : "Offline"}
                        </span>
                        <span className="work-pill">
                          {machine.role === "host" ? "Host" : "Connected"}
                        </span>
                        <span className="field-hint">{formatMachineOs(machine.os)}</span>
                        {isThisComputer && <span className="work-pill">This computer</span>}
                      </>
                    )}
                  </div>

                  {!isRenaming && (
                    <div className="settings-row-actions">
                      <button
                        type="button"
                        className="icon"
                        aria-label={`Rename ${machine.display_name}`}
                        title="Rename computer"
                        disabled={busy}
                        onClick={() => {
                          setRenamingId(machine.id);
                          setRenameDraft(machine.display_name);
                        }}
                      >
                        <Pencil size={14} />
                      </button>
                      {machine.role === "remote" && (
                        <button
                          type="button"
                          className="button"
                          disabled={busy}
                          onClick={() => setConfirmRevoke(machine)}
                        >
                          <Unlink size={13} />
                          Disconnect
                        </button>
                      )}
                      {!machine.online && (
                        <button
                          type="button"
                          className="icon is-danger"
                          aria-label={`Remove ${machine.display_name}`}
                          title="Remove offline computer"
                          disabled={busy}
                          onClick={() => setConfirmRemove(machine)}
                        >
                          <Trash2 size={14} />
                        </button>
                      )}
                    </div>
                  )}
                </div>

                {showBackgroundToggle && (
                  <label className="computer-background-toggle">
                    <input
                      type="checkbox"
                      checked={desktopComputer.keep_available_in_background}
                      disabled={busy}
                      onChange={(e) => void onToggleBackground(e.target.checked)}
                    />
                    <span className="computer-background-text">
                      <strong>Keep this computer available for Work in the background</strong>
                      <span className="field-hint">
                        Closing the window keeps Kadan in the system tray so you can run work here
                        from other devices.
                      </span>
                    </span>
                  </label>
                )}

                {machine.harnesses.length > 0 && (
                  <div className="computer-harnesses" aria-label="Coding assistants on this computer">
                    {machine.harnesses.map((harness) => {
                      const st = harnessMachineStatus(harness);
                      return (
                        <span
                          key={harness.id}
                          className={`computer-harness-chip is-${st.tone}`}
                          title={`${harness.display_name}: ${st.label}`}
                        >
                          <ProviderIcon harness={harness.id} size={13} />
                          <span>{harness.display_name}</span>
                          <span className="computer-harness-state">{st.label}</span>
                        </span>
                      );
                    })}
                  </div>
                )}

                <div className="computer-projects">
                  <div className="computer-projects-head">
                    <span className="field-hint">
                      {machineProjects.length === 0
                        ? "No project folders yet"
                        : `${machineProjects.length} ${machineProjects.length === 1 ? "project" : "projects"}`}
                    </span>
                    {machine.online && (
                      <button
                        type="button"
                        className="button computer-add-folder"
                        disabled={busy}
                        onClick={() => void onAddFolderForMachine(machine)}
                      >
                        <FolderPlus size={13} />
                        Add folder
                      </button>
                    )}
                  </div>
                  {machineProjects.length > 0 && (
                    <ul className="computer-project-list">
                      {machineProjects.map((project) => (
                        <li key={project.id} className="computer-project-item">
                          <div className="settings-project-info">
                            <Folder size={14} aria-hidden="true" />
                            <div className="settings-project-text">
                              <strong>{project.title}</strong>
                              <span className="field-hint">{project.root_path}</span>
                            </div>
                          </div>
                          <button
                            type="button"
                            className="icon"
                            aria-label={`Remove ${project.title}`}
                            disabled={busy}
                            onClick={() => setConfirmRemoveFolder(project)}
                          >
                            <Trash2 size={14} />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {confirmRevoke && (
        <ConfirmDialog
          title={`Disconnect "${confirmRevoke.display_name}"?`}
          message="It goes offline right away. Sign in on it again to use it. Its tasks stay saved."
          confirm="Disconnect"
          onConfirm={() => onRevokeMachine(confirmRevoke)}
          onClose={() => setConfirmRevoke(null)}
        />
      )}

      {confirmRemove && (
        <ConfirmDialog
          title={`Remove "${confirmRemove.display_name}"?`}
          message="Its folders and tasks are deleted from Kadan. Files on that computer stay. This can't be undone."
          confirm="Remove"
          onConfirm={() => onDeleteMachine(confirmRemove)}
          onClose={() => setConfirmRemove(null)}
        />
      )}

      {confirmRemoveFolder && (
        <RemoveFolderDialog
          project={confirmRemoveFolder}
          onConfirm={() => onDeleteProject(confirmRemoveFolder)}
          onClose={() => setConfirmRemoveFolder(null)}
        />
      )}
    </section>
  );
}
