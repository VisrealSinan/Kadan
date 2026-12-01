import { useCallback, useEffect, useState } from "react";
import { Server } from "lucide-react";
import ComputersSettings from "../ComputersSettings";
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
  /** The list has loaded once; until then a failed load shows only the problem, never "No computers yet". */
  const [loaded, setLoaded] = useState(false);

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
      setLoaded(true);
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
      <ProblemMessage error={error} onDismiss={loaded ? () => setError("") : undefined} />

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

      {loaded && <ComputersSettings
        machines={machines}
        projects={projects}
        desktopComputer={desktopComputer}
        busy={busy}
        onRenameMachine={handleRenameMachine}
        onRevokeMachine={handleRevokeMachine}
        onDeleteMachine={handleDeleteMachine}
        onAddFolderForMachine={(machine) => handleAddFolder(machine)}
        onAddFolder={() => handleAddFolder()}
        onDeleteProject={handleDeleteProject}
        onToggleBackground={handleToggleBackground}
        onSignInAgain={onOpenServerSettings}
      />}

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
