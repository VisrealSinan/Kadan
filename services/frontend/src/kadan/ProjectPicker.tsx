import { useCallback, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Folder, FolderPlus, Monitor, Settings } from "lucide-react";
import { usePopover } from "./popover";
import type { WorkMachine, WorkProject } from "./work";

interface Props {
  projects: WorkProject[];
  machines?: WorkMachine[];
  value: string;
  disabled?: boolean;
  onChange: (projectId: string) => void;
  onAddFolder: (machineId?: string) => void;
  onManage?: () => void;
}

interface MachineGroup {
  id: string;
  name: string;
  online: boolean;
  role: "host" | "remote";
  projects: WorkProject[];
}

function buildMachineGroups(
  projects: WorkProject[],
  machines?: WorkMachine[],
): MachineGroup[] {
  const byId = new Map<string, MachineGroup>();
  for (const m of machines ?? []) {
    byId.set(m.id, {
      id: m.id,
      name: m.display_name,
      online: m.online,
      role: m.role,
      projects: [],
    });
  }
  for (const p of projects) {
    const mid = p.machine_id ?? "__default__";
    let group = byId.get(mid);
    if (!group) {
      group = {
        id: mid,
        name: p.machine_name ?? "This computer",
        online: p.machine_online ?? true,
        role: "host",
        projects: [],
      };
      byId.set(mid, group);
    }
    group.projects.push(p);
  }
  return Array.from(byId.values()).sort((a, b) => {
    if (a.role !== b.role) return a.role === "host" ? -1 : 1;
    if (a.online !== b.online) return a.online ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
}

export default function ProjectPicker({
  projects,
  machines,
  value,
  disabled,
  onChange,
  onAddFolder,
  onManage,
}: Props) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  const placement = usePopover(open, close, rootRef, 320);

  const groups = useMemo(() => buildMachineGroups(projects, machines), [projects, machines]);
  const multiComputer = groups.length > 1;
  const current = projects.find((p) => p.id === value) ?? null;
  const currentMachine = current
    ? groups.find((g) => g.id === (current.machine_id ?? "__default__")) ?? null
    : null;
  const currentOffline = Boolean(current && currentMachine && !currentMachine.online);

  if (projects.length === 0 && !multiComputer) {
    const firstOnline = groups.find((g) => g.online);
    return (
      <button
        type="button"
        className="work-meta-btn"
        disabled={disabled}
        onClick={() => onAddFolder(firstOnline?.id !== "__default__" ? firstOnline?.id : undefined)}
      >
        <FolderPlus size={14} />
        Add a project folder
      </button>
    );
  }

  const triggerText = current
    ? multiComputer && currentMachine
      ? `${current.title} · ${currentMachine.name}`
      : current.title
    : "Choose project";

  return (
    <div className="project-picker" ref={rootRef}>
      <button
        type="button"
        className={`work-meta-btn ${open ? "is-open" : ""} ${currentOffline ? "is-offline" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Project: ${triggerText}`}
        title={current?.root_path}
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
      >
        {currentOffline ? (
          <span className="work-machine-dot is-offline" aria-hidden="true" />
        ) : (
          <Folder size={14} />
        )}
        <span className="work-meta-btn-label">{triggerText}</span>
        <ChevronDown size={13} className="work-meta-chevron" />
      </button>
      {open && (
        <div className={`menu project-picker-menu is-${placement}`} role="menu">
          {multiComputer ? (
            groups.map((group, idx) => (
              <div key={group.id} className="project-picker-group">
                {idx > 0 && <hr />}
                <div className="project-picker-computer">
                  <span
                    className={`work-machine-dot ${group.online ? "is-online" : "is-offline"}`}
                    aria-hidden="true"
                  />
                  <Monitor size={12} aria-hidden="true" />
                  <span className="project-picker-computer-name">{group.name}</span>
                  {!group.online && <span className="project-picker-offline">Offline</span>}
                </div>
                {group.projects.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    role="menuitemradio"
                    aria-checked={p.id === value}
                    className={!group.online ? "is-muted" : ""}
                    title={p.root_path}
                    onClick={() => {
                      onChange(p.id);
                      setOpen(false);
                    }}
                  >
                    <Folder size={14} />
                    <span className="menu-text">{p.title}</span>
                    {p.id === value && <Check size={14} className="menu-check" />}
                  </button>
                ))}
                {group.online && (
                  <button
                    type="button"
                    role="menuitem"
                    className="project-picker-add-inline"
                    onClick={() => {
                      setOpen(false);
                      onAddFolder(group.id === "__default__" ? undefined : group.id);
                    }}
                  >
                    <FolderPlus size={13} />
                    <span className="menu-text">Add folder on {group.name}…</span>
                  </button>
                )}
              </div>
            ))
          ) : (
            <>
              <p className="menu-label">
                {groups[0] && groups[0].id !== "__default__" ? groups[0].name : "Projects"}
              </p>
              {projects.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  role="menuitemradio"
                  aria-checked={p.id === value}
                  title={p.root_path}
                  onClick={() => {
                    onChange(p.id);
                    setOpen(false);
                  }}
                >
                  <Folder size={14} />
                  <span className="menu-text">{p.title}</span>
                  {p.id === value && <Check size={14} className="menu-check" />}
                </button>
              ))}
              <hr />
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  const onlyId = groups[0]?.id;
                  onAddFolder(onlyId && onlyId !== "__default__" ? onlyId : undefined);
                }}
              >
                <FolderPlus size={14} />
                <span className="menu-text">Add folder…</span>
              </button>
            </>
          )}
          {onManage && (
            <>
              <hr />
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  onManage();
                }}
              >
                <Settings size={14} />
                <span className="menu-text">Manage computers &amp; projects</span>
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
