use crate::config::RunMode;
use axum::http::header::{COOKIE, ORIGIN};
use serde::{Deserialize, Serialize};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use tokio::process::{Child, Command};
use tokio::sync::Mutex;

#[derive(Debug, Clone)]
pub struct SidecarPaths {
    pub python_bin: Option<PathBuf>,
    pub services_root: Option<PathBuf>,
}

fn find_first_existing(candidates: &[PathBuf]) -> Option<PathBuf> {
    candidates.iter().find(|p| p.exists()).cloned()
}

pub fn discover_sidecar_paths(resource_dir: Option<&Path>) -> SidecarPaths {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()));
    let dev_repo = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(|p| p.parent())
        .and_then(|p| p.parent())
        .map(|p| p.to_path_buf());

    let mut python_candidates = Vec::new();
    let mut services_candidates = Vec::new();

    if let Ok(explicit_py) = std::env::var("KADAN_DESKTOP_PYTHON") {
        if !explicit_py.trim().is_empty() {
            python_candidates.push(PathBuf::from(explicit_py));
        }
    }
    if let Ok(explicit_services) = std::env::var("KADAN_DESKTOP_SERVICES_DIR") {
        if !explicit_services.trim().is_empty() {
            services_candidates.push(PathBuf::from(explicit_services));
        }
    }

    if let Some(res) = resource_dir {
        // "runtime" is the bundled server runtime, which also carries the Work package.
        for name in ["work-runtime", "runtime"] {
            let rt = res.join(name);
            #[cfg(windows)]
            python_candidates.push(rt.join("venv/Scripts/python.exe"));
            #[cfg(not(windows))]
            python_candidates.push(rt.join("venv/bin/python"));
            services_candidates.push(rt.join("services"));
        }
    }

    if let Some(exe) = exe_dir {
        let rt = exe.join("work-runtime");
        #[cfg(windows)]
        python_candidates.push(rt.join("venv/Scripts/python.exe"));
        #[cfg(not(windows))]
        python_candidates.push(rt.join("venv/bin/python"));
        services_candidates.push(rt.join("services"));
    }

    if let Some(repo) = dev_repo {
        let bundled_runtime = repo.join("apps/kadan/src-tauri/resources/runtime");
        #[cfg(windows)]
        {
            python_candidates.push(bundled_runtime.join("venv/Scripts/python.exe"));
            python_candidates.push(repo.join(".venv/Scripts/python.exe"));
        }
        #[cfg(not(windows))]
        {
            python_candidates.push(bundled_runtime.join("venv/bin/python"));
            python_candidates.push(repo.join(".venv/bin/python"));
        }
        services_candidates.push(bundled_runtime.join("services"));
        services_candidates.push(repo.join("services"));
    }

    SidecarPaths {
        python_bin: find_first_existing(&python_candidates),
        services_root: find_first_existing(&services_candidates),
    }
}

fn allocate_loopback_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("Could not allocate a local port for Work: {e}"))?;
    let port = listener
        .local_addr()
        .map_err(|e| format!("Could not read allocated local port for Work: {e}"))?
        .port();
    drop(listener);
    Ok(port)
}

fn build_pythonpath(services_root: &Path) -> String {
    let mut parts: Vec<PathBuf> = vec![services_root.join("kadan"), services_root.join("tracing")];
    if let Ok(existing) = std::env::var("PYTHONPATH") {
        if !existing.trim().is_empty() {
            parts.push(PathBuf::from(existing));
        }
    }
    std::env::join_paths(parts)
        .ok()
        .and_then(|os| os.into_string().ok())
        .unwrap_or_else(|| services_root.join("kadan").display().to_string())
}

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const LOCAL_AUTH_TOKEN_HEADER: &str = "x-kadan-local-token";
pub const OWNER_SESSION_COOKIE: &str = "kadan_session";

#[derive(Clone, PartialEq, Serialize)]
pub struct WorkUpstream {
    pub active_host: String,
    pub machine_id: String,
    pub machine_role: &'static str,
    pub app_version: &'static str,
    pub local_auth_token: Option<String>,
    pub device_token: Option<String>,
    pub session_cookie: Option<String>,
}

impl WorkUpstream {
    pub fn has_auth(&self) -> bool {
        self.local_auth_token.is_some()
            || self.device_token.is_some()
            || self.session_cookie.is_some()
    }

    pub async fn mark_offline(&self, client: &reqwest::Client) -> Result<(), String> {
        if !self.has_auth() {
            return Ok(());
        }
        let path = format!("/kadan/api/work/machines/{}/offline", self.machine_id);
        let mut request = client
            .post(format!("{}{path}", self.active_host))
            .timeout(Duration::from_secs(2));
        if let Some(token) = &self.local_auth_token {
            request = request.header(LOCAL_AUTH_TOKEN_HEADER, token);
        } else if let Some(token) = &self.device_token {
            request = request.bearer_auth(token);
        } else if let Some(cookie) = &self.session_cookie {
            let origin = url::Url::parse(&self.active_host)
                .map_err(|error| error.to_string())?
                .origin()
                .ascii_serialization();
            request = request
                .header(COOKIE, format!("{OWNER_SESSION_COOKIE}={cookie}"))
                .header(ORIGIN, origin);
        }
        let response = request.send().await.map_err(|error| error.to_string())?;
        if !response.status().is_success() {
            return Err(format!("Kadan Server returned {}", response.status()));
        }
        Ok(())
    }
}

#[derive(Deserialize)]
pub struct WorkHealth {
    pub auth_revoked: bool,
}

struct RunningSidecar {
    base_url: String,
    upstream: WorkUpstream,
    child: Option<Child>,
}

impl RunningSidecar {
    async fn stop(mut self, client: &reqwest::Client) {
        // The sidecar closes its runner when its machine ID is cleared. Use the
        // same shutdown path on Windows and Linux, then stop the local process.
        let detached = serde_json::json!({
            "active_host": self.upstream.active_host,
            "machine_id": null,
            "machine_role": RunMode::Connect.work_role(),
            "app_version": APP_VERSION,
            "local_auth_token": null,
            "device_token": null,
            "session_cookie": null,
        });
        let graceful = client
            .put(format!("{}/api/work/upstream", self.base_url))
            .json(&detached)
            .timeout(Duration::from_secs(3))
            .send()
            .await
            .and_then(reqwest::Response::error_for_status);
        if let Err(error) = graceful {
            eprintln!("Could not stop the Work runner gracefully: {error}");
        }
        if let Some(child) = &mut self.child {
            if let Err(error) = child.kill().await {
                eprintln!("Could not stop the local Work process: {error}");
            }
        }
    }
}

#[derive(Clone)]
pub struct WorkSidecar {
    resource_dir: Option<PathBuf>,
    #[cfg(test)]
    fixed_url: Option<String>,
    state: Arc<Mutex<Option<RunningSidecar>>>,
    app_exiting: Arc<AtomicBool>,
}

impl WorkSidecar {
    pub fn new(resource_dir: Option<PathBuf>) -> Self {
        Self {
            resource_dir,
            #[cfg(test)]
            fixed_url: None,
            state: Arc::new(Mutex::new(None)),
            app_exiting: Arc::new(AtomicBool::new(false)),
        }
    }

    #[cfg(test)]
    pub fn fixed_url(url: String) -> Self {
        Self {
            fixed_url: Some(url),
            ..Self::new(None)
        }
    }

    pub async fn ensure_running(
        &self,
        client: &reqwest::Client,
        upstream: WorkUpstream,
    ) -> Result<String, String> {
        let mut guard = self.state.lock().await;
        if self.app_exiting.load(Ordering::Relaxed) {
            return Err("Kadan is closing.".to_string());
        }
        if let Some(running) = guard.as_mut() {
            let still_alive = match running.child.as_mut() {
                Some(child) => child.try_wait().map_err(|e| e.to_string())?.is_none(),
                None => true,
            };
            if still_alive {
                if running.upstream != upstream {
                    update_upstream(client, &running.base_url, &upstream).await?;
                    running.upstream = upstream;
                }
                return Ok(running.base_url.clone());
            }
            *guard = None;
        }

        #[cfg(test)]
        if let Some(url) = &self.fixed_url {
            update_upstream(client, url, &upstream).await?;
            *guard = Some(RunningSidecar {
                base_url: url.clone(),
                upstream,
                child: None,
            });
            return Ok(url.clone());
        }

        let paths = discover_sidecar_paths(self.resource_dir.as_deref());
        let python_bin = paths.python_bin.ok_or_else(|| {
            "Local Work runtime is not available on this computer (Python environment not found)."
                .to_string()
        })?;
        let services_root = paths.services_root.ok_or_else(|| {
            "Local Work runtime files were not found on this computer.".to_string()
        })?;

        let port = allocate_loopback_port()?;
        let base_url = format!("http://127.0.0.1:{port}");
        let active_host = upstream.active_host.trim_end_matches('/');
        let tsuchi_url = format!("{active_host}/tsuchi");
        let hikari_url = format!("{active_host}/hikari");

        let mut cmd = Command::new(&python_bin);
        cmd.args([
            "-m",
            "kadan.work.desktop_server",
            "--host",
            "127.0.0.1",
            "--port",
            &port.to_string(),
            "--active-host",
            active_host,
            "--machine-id",
            &upstream.machine_id,
            "--machine-role",
            upstream.machine_role,
            "--app-version",
            upstream.app_version,
        ])
        .env("PYTHONPATH", build_pythonpath(&services_root))
        .env("KADAN_TSUCHI_URL", &tsuchi_url)
        .env("KADAN_HIKARI_URL", &hikari_url)
        .env("KADAN_MACHINE_ID", &upstream.machine_id)
        .env("KADAN_MACHINE_ROLE", upstream.machine_role)
        .env("KADAN_APP_VERSION", upstream.app_version)
        .env("KADAN_MACHINE_OS", std::env::consts::OS)
        .env_remove("KADAN_DEVICE_TOKEN")
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::inherit())
        .kill_on_drop(true);
        if let Some(hostname) = sysinfo::System::host_name() {
            cmd.env("KADAN_MACHINE_HOSTNAME", hostname);
        }
        for (name, value) in [
            ("KADAN_LOCAL_AUTH_TOKEN", &upstream.local_auth_token),
            ("KADAN_SESSION_COOKIE", &upstream.session_cookie),
            ("KADAN_WORK_DEVICE_TOKEN", &upstream.device_token),
        ] {
            // Use only the active connection's credentials, even if the runtime has a .env file.
            cmd.env(name, value.as_deref().unwrap_or_default());
        }

        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Could not start local Work runtime: {e}"))?;

        let health_url = format!("{base_url}/api/work/health");
        for _ in 0..80 {
            if self.app_exiting.load(Ordering::Relaxed) {
                child.kill().await.map_err(|error| error.to_string())?;
                return Err("Kadan is closing.".to_string());
            }
            if let Some(status) = child.try_wait().map_err(|e| e.to_string())? {
                return Err(format!(
                    "Local Work runtime exited before becoming ready ({status})."
                ));
            }
            if client
                .get(&health_url)
                .timeout(Duration::from_millis(250))
                .send()
                .await
                .is_ok_and(|response| response.status().is_success())
            {
                let update = update_upstream(client, &base_url, &upstream).await;
                *guard = Some(RunningSidecar {
                    base_url: base_url.clone(),
                    upstream,
                    child: Some(child),
                });
                update?;
                return Ok(base_url);
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }

        if let Err(error) = child.kill().await {
            eprintln!("Could not stop the local Work process after startup failed: {error}");
        }
        Err("Timed out waiting for the local Work runtime to start.".to_string())
    }

    pub async fn health(
        &self,
        client: &reqwest::Client,
        upstream: &WorkUpstream,
    ) -> Option<WorkHealth> {
        let url = {
            let guard = self.state.lock().await;
            let running = guard
                .as_ref()
                .filter(|running| &running.upstream == upstream)?;
            running.base_url.clone()
        };
        client
            .get(format!("{url}/api/work/health"))
            .timeout(Duration::from_millis(500))
            .send()
            .await
            .ok()?
            .error_for_status()
            .ok()?
            .json()
            .await
            .ok()
    }

    pub async fn shutdown(&self, client: &reqwest::Client) -> bool {
        let Some(running) = self.state.lock().await.take() else {
            return false;
        };
        let upstream = running.upstream.clone();
        running.stop(client).await;
        // Send after stopping the process so a final heartbeat cannot undo it.
        if let Err(error) = upstream.mark_offline(client).await {
            eprintln!("Could not mark this Work computer offline: {error}");
        }
        true
    }

    pub fn cancel_startup_for_exit(&self) {
        self.app_exiting.store(true, Ordering::Relaxed);
    }
}

async fn update_upstream(
    client: &reqwest::Client,
    url: &str,
    upstream: &WorkUpstream,
) -> Result<(), String> {
    client
        .put(format!("{url}/api/work/upstream"))
        .json(upstream)
        .timeout(Duration::from_secs(5))
        .send()
        .await
        .and_then(reqwest::Response::error_for_status)
        .map_err(|error| format!("Could not update the local Work connection: {error}"))?;
    Ok(())
}
