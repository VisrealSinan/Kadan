import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronUp, Folder, GitBranch, HardDrive, Monitor, X } from "lucide-react";
import {
  browseWorkFilesystem,
  type FilesystemBrowseResponse,
  type WorkMachine,
} from "./work";
import ProblemMessage from "./ProblemMessage";

interface Props {
  machineId?: string | null;
  machineName?: string | null;
  machines?: WorkMachine[];
  onSelect: (path: string, machineId?: string) => void;
  onClose: () => void;
}

function folderBasename(path: string): string {
  const trimmed = path.replace(/[\\/]+$/, "");
  if (!trimmed) return path;
  const idx = Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\"));
  return idx >= 0 ? trimmed.slice(idx + 1) || trimmed : trimmed;
}

export default function FolderPickerDialog({
  machineId,
  machineName,
  machines,
  onSelect,
  onClose,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const onlineMachines = useMemo(
    () => (machines ?? []).filter((m) => m.online),
    [machines],
  );
  const [selectedMachineId, setSelectedMachineId] = useState<string>(
    () => machineId ?? onlineMachines[0]?.id ?? "",
  );
  const [browser, setBrowser] = useState<FilesystemBrowseResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>("");

  const activeMachineId = selectedMachineId || machineId || undefined;
  const activeMachine =
    onlineMachines.find((m) => m.id === activeMachineId) ??
    (machines ?? []).find((m) => m.id === activeMachineId) ??
    null;
  const activeMachineName = activeMachine?.display_name ?? machineName ?? null;
  const showComputerPicker = !machineId && onlineMachines.length > 1;

  const lastLoad = useRef<[string | undefined, string | undefined]>([undefined, undefined]);
  const load = useCallback(
    async (path?: string, targetMachineId?: string) => {
      lastLoad.current = [path, targetMachineId];
      setLoading(true);
      try {
        const next = await browseWorkFilesystem(path, targetMachineId ?? activeMachineId);
        setBrowser(next);
        setError("");
      } catch (err) {
        setBrowser(null);
        setError(err);
      } finally {
        setLoading(false);
      }
    },
    [activeMachineId],
  );

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  useEffect(() => {
    void load(undefined, activeMachineId);
  }, [activeMachineId, load]);

  const currentPath = browser?.current_path ?? "";
  const label = currentPath ? folderBasename(currentPath) : "folder";
  const roots = browser?.roots ?? [];

  return (
    <dialog
      ref={dialog}
      className="rename-agent folder-picker-dialog"
      aria-labelledby="folder-picker-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <div className="folder-picker-body">
        <div className="folder-picker-head">
          <h2 id="folder-picker-title">
            {activeMachineName ? `Choose folder on ${activeMachineName}` : "Choose folder"}
          </h2>
          <button type="button" className="icon" aria-label="Close" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        {showComputerPicker && (
          <div className="work-folder-computers" role="group" aria-label="Choose computer">
            {onlineMachines.map((machine) => (
              <button
                key={machine.id}
                type="button"
                className={`work-root-chip ${machine.id === activeMachineId ? "is-active" : ""}`}
                aria-pressed={machine.id === activeMachineId}
                disabled={loading}
                onClick={() => setSelectedMachineId(machine.id)}
              >
                <Monitor size={13} aria-hidden="true" />
                <span>{machine.display_name}</span>
              </button>
            ))}
          </div>
        )}

        {roots.length > 0 && (
          <div className="work-folder-roots" aria-label="Quick locations">
            {roots.map((root) => (
              <button
                key={root.path}
                type="button"
                className={`work-root-chip ${currentPath === root.path ? "is-active" : ""}`}
                disabled={loading}
                title={root.path}
                onClick={() => void load(root.path, activeMachineId)}
              >
                <HardDrive size={12} aria-hidden="true" />
                <span>{root.name}</span>
              </button>
            ))}
          </div>
        )}

        <div className="work-folder-bar">
          <span className="work-folder-current" title={currentPath}>
            {currentPath || (loading ? "Loading…" : "Unavailable")}
          </span>
          {browser?.parent_path && (
            <button
              type="button"
              className="button"
              disabled={loading}
              onClick={() => void load(browser.parent_path ?? undefined, activeMachineId)}
            >
              <ChevronUp size={14} />
              Up
            </button>
          )}
        </div>

        <ProblemMessage
          error={error}
          about={{ item: "folder" }}
          retrying={loading}
          onRetry={() => void load(...lastLoad.current)}
        />

        <div className="work-folder-list" role="listbox" aria-label="Folders">
          {(browser?.entries ?? []).length === 0 && !loading ? (
            error ? null : <p className="panel-hint work-empty-hint">No subfolders here</p>
          ) : (
            (browser?.entries ?? []).map((entry) => (
              <button
                key={entry.path}
                type="button"
                className="work-folder-entry"
                onClick={() => void load(entry.path, activeMachineId)}
              >
                <Folder size={14} />
                <span className="work-folder-entry-name">{entry.name}</span>
                {entry.is_git_repo && (
                  <span className="work-folder-git" title="Git repository">
                    <GitBranch size={11} aria-hidden="true" />
                    git
                  </span>
                )}
              </button>
            ))
          )}
        </div>

        <div className="form-actions">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="primary"
            disabled={!currentPath || loading}
            onClick={() => {
              if (currentPath) onSelect(currentPath, activeMachineId);
            }}
          >
            Select {label}
          </button>
        </div>
      </div>
    </dialog>
  );
}
