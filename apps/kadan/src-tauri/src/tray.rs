use crate::config::RunMode;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager};

struct TrayStatus(MenuItem<tauri::Wry>);

pub fn should_hide_to_tray_on_close(
    mode: RunMode,
    has_active_server: bool,
    keep_available_in_background: bool,
) -> bool {
    mode == RunMode::Host || (has_active_server && keep_available_in_background)
}

pub fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let status = MenuItem::with_id(app, "status", "Kadan", false, None::<&str>)?;
    let open = MenuItem::with_id(app, "open", "Open Kadan", true, None::<&str>)?;
    let sep = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Kadan", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&status, &open, &sep, &quit])?;

    let mut builder = TrayIconBuilder::new()
        .menu(&menu)
        .tooltip("Kadan")
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_main_window(tray.app_handle());
            }
        })
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => show_main_window(app),
            "quit" => app.exit(0),
            _ => {}
        });

    if let Some(img) = app.default_window_icon().cloned() {
        builder = builder.icon(img);
    }
    builder.build(app)?;
    app.manage(TrayStatus(status));
    Ok(())
}

pub fn update_status(
    app: &AppHandle,
    mode: RunMode,
    has_server: bool,
    keep_available_in_background: bool,
    is_signed_in: bool,
) {
    let text = match (mode, has_server, is_signed_in, keep_available_in_background) {
        (RunMode::Host, _, _, _) => "Kadan Server",
        (RunMode::Connect, false, _, _) => "Choose a Kadan Server",
        (RunMode::Connect, true, false, _) => "Sign in to make this computer available for Work",
        (RunMode::Connect, true, true, true) => "Available for Work",
        (RunMode::Connect, true, true, false) => "Available for Work while Kadan is open",
    };
    let app = app.clone();
    let handle = app.clone();
    if let Err(error) = app.run_on_main_thread(move || {
        if let Some(status) = handle.try_state::<TrayStatus>() {
            if let Err(error) = status.0.set_text(text) {
                eprintln!("Could not update the tray menu: {error}");
            }
        }
    }) {
        eprintln!("Could not update the tray menu: {error}");
    }
}

pub fn show_main_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hosting_always_stays_in_the_tray() {
        assert!(should_hide_to_tray_on_close(RunMode::Host, false, false));
    }

    #[test]
    fn connecting_stays_in_the_tray_only_with_a_server_and_background_enabled() {
        assert!(should_hide_to_tray_on_close(RunMode::Connect, true, true));
        assert!(!should_hide_to_tray_on_close(RunMode::Connect, true, false));
        assert!(!should_hide_to_tray_on_close(RunMode::Connect, false, true));
        assert!(!should_hide_to_tray_on_close(
            RunMode::Connect,
            false,
            false
        ));
    }
}
