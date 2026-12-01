import { useCallback, useEffect, useState } from "react";
import { Folder, Plus, Server, Trash2 } from "lucide-react";
import ComputersSettings, { RemoveFolderDialog } from "../ComputersSettings";
import FolderPickerDialog from "../FolderPickerDialog";
import ProblemMessage from "../ProblemMessage";
import { retryable } from "../problem";
import {
  getDesktopWorkComputer,
  pickDesktopFolder,
  updateDesktopWorkComputer,
  type DesktopWorkComputer,
} from "../desktop";
import {
  createWorkProject,
  deleteWorkMachine,
  deleteWorkProject,
  listWorkMachines,
  listWorkProjects,
  revokeWorkMachine,
  updateWorkMachine,
  type WorkMachine,
  type WorkProject,
} from "../work";
import type { SettingsSectionProps } from "./types";

export default function ComputersSection({
  desktopMode,
  desktopHost,
  status,
  onOpenServerSettings,
  onChanged,
}: SettingsSectionProps) {
  const [projects, setProjects] = useState<WorkProject[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>("");
  const [folderDialogOpen, setFolderDialogOpen] = useState(false);
  const [machines, setMachines] = useState<WorkMachine[]>([]);
  const [desktopComputer, setDesktopComputer] = useState<DesktopWorkComputer | null>(null);
  const [folderDialogMachine, setFolderDialogMachine] = useState<{
    id?: string;
    name?: string;
  }>({});
  const [confirmRemoveFolder, setConfirmRemoveFolder] = useState<WorkProject | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [projList, machineList, localComp] = await Promise.all([
        listWorkProjects(),
        listWorkMachines().catch(() => [] as WorkMachine[]),
        desktopMode ? getDesktopWorkComputer() : Promise.resolve(null),
      ]);
      setProjects(projList);
      setMachines(machineList);
      setDesktopComputer(localComp);
      setError("");
    } catch (err) {
      setError(retryable(err, () => void refresh()));
    }
  }, [desktopMode]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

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

  const serverDot = !status
    ? ""
    : status.tsuchi.state !== "ready" || status.hikari.state === "unavailable"
      ? "down"
      : status.hikari.state !== "ready"
        ? "warn"
        : "ready";

  return (
    <>
      <ProblemMessage error={error} onDismiss={() => setError("")} />

      {desktopMode && onOpenServerSettings && (
        <section className="page-card settings-card" aria-labelledby="where-kadan-runs-title">
          <header className="settings-section-head">
            <h2 id="where-kadan-runs-title">Where Kadan runs</h2>
          </header>
          <div className="settings-row">
            <div className="settings-row-main">
              <span className={`dot ${serverDot}`} aria-hidden="true" />
              <strong>{!desktopHost || desktopHost === "This computer" ? "This computer" : "Another computer"}</strong>
            </div>
            <button className="button" onClick={onOpenServerSettings}>
              <Server size={14} />
              Change
            </button>
          </div>
        </section>
      )}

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
    </>
  );
}
