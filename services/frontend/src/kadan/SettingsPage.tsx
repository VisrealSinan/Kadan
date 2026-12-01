import { SECTION_COMPONENTS } from "./settings/registry";
import {
  DEFAULT_SETTINGS_SECTION,
  SETTINGS_SECTIONS,
  settingsSectionTitle,
  type SettingsSectionId,
} from "./settings/sections";
import type { Status } from "./types";

interface Props {
  desktopMode: boolean;
  desktopHost?: string;
  status: Status | null;
  /** The section to show. Settings opens at the first section when none is given. */
  section?: SettingsSectionId;
  /** True when another screen linked straight to `section`. */
  linked?: boolean;
  onSection: (section: SettingsSectionId) => void;
  onBackToGroupChat?: () => void;
  onOpenServerSettings?: () => void;
  onChanged: () => void;
}

/** The Settings page: the list of sections and the one being shown. Each section is its own file. */
export default function SettingsPage({
  desktopMode,
  desktopHost,
  status,
  section = DEFAULT_SETTINGS_SECTION,
  linked = false,
  onSection,
  onBackToGroupChat,
  onOpenServerSettings,
  onChanged,
}: Props) {
  const Section = SECTION_COMPONENTS[section];

  return (
    <section className="page settings-page" aria-labelledby="settings-title">
      <div className="page-inner settings-layout">
        <header className="settings-head">
          <h1 id="settings-title">Settings</h1>
        </header>

        <div className="settings-body">
          <nav className="settings-nav" aria-label="Settings sections">
            {SETTINGS_SECTIONS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={item.id === section ? "selected" : ""}
                aria-current={item.id === section ? "page" : undefined}
                onClick={() => onSection(item.id)}
              >
                {item.title}
              </button>
            ))}
          </nav>

          <div className="settings-section" role="region" aria-labelledby="settings-section-title">
            <h2 id="settings-section-title" className="settings-section-title">
              {settingsSectionTitle(section)}
            </h2>
            <Section
              key={section}
              desktopMode={desktopMode}
              desktopHost={desktopHost}
              status={status}
              linked={linked}
              onBackToGroupChat={onBackToGroupChat}
              onOpenServerSettings={onOpenServerSettings}
              onOpenSection={onSection}
              onChanged={onChanged}
            />
          </div>
        </div>
      </div>
    </section>
  );
}
