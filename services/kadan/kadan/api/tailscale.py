"""Tailscale & Tailscale Funnel detection, sign-in, and HTTPS sharing manager.

Drives the local ``tailscale`` CLI safely using argument arrays (never a shell),
bounded timeouts, and Windows ``CREATE_NO_WINDOW`` flags so non-technical users
can set up private Tailnet HTTPS and public Funnel sharing entirely from
Kadan's desktop UI on both Windows and Linux.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import ntpath
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel

TailscalePlatform = Literal["windows", "linux", "macos", "other"]
TailscaleConnectionState = Literal[
    "not_installed",
    "service_stopped",
    "needs_login",
    "needs_approval",
    "stopped",
    "starting",
    "connected",
    "error",
]
TailscaleSharingMode = Literal["off", "tailnet", "funnel"]
TailscaleActivationKind = Literal["funnel", "https", "approval"]

TAILSCALE_DOWNLOAD_URLS: dict[TailscalePlatform, str] = {
    "windows": "https://tailscale.com/download/windows",
    "linux": "https://tailscale.com/download/linux",
    "macos": "https://tailscale.com/download/mac",
    "other": "https://tailscale.com/download",
}
TAILSCALE_MACHINES_URL = "https://login.tailscale.com/admin/machines"
TAILSCALE_DNS_SETTINGS_URL = "https://login.tailscale.com/admin/dns"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

STATUS_TIMEOUT_SECONDS = 10.0
ACTION_TIMEOUT_SECONDS = 20.0
LOGIN_URL_WAIT_SECONDS = 12.0
LOGIN_BACKGROUND_TTL_SECONDS = 300.0
MAX_CLI_OUTPUT_BYTES = 256 * 1024

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_TAILSCALE_URL_RE = re.compile(r"https://login\.tailscale\.com/[^\s<>'\"`]+")


class TailscaleStatus(BaseModel):
    installed: bool = False
    platform: TailscalePlatform = "other"
    state: TailscaleConnectionState = "not_installed"
    backend_state: str | None = None
    online: bool = False
    dns_name: str | None = None
    https_url: str | None = None
    tailnet_name: str | None = None
    account_name: str | None = None
    auth_url: str | None = None
    https_capable: bool = False
    funnel_capable: bool = False
    serve_enabled: bool = False
    funnel_enabled: bool = False
    sharing_mode: TailscaleSharingMode = "off"
    target_port: int = 8000
    conflict_target: str | None = None
    activation_url: str | None = None
    activation_kind: TailscaleActivationKind | None = None
    download_url: str = TAILSCALE_DOWNLOAD_URLS["other"]
    permission_denied: bool = False
    message: str = ""
    error_code: str | None = None


class TailscaleActionResult(BaseModel):
    ok: bool
    status: TailscaleStatus
    auth_url: str | None = None
    activation_url: str | None = None
    activation_kind: TailscaleActivationKind | None = None
    message: str
    error_code: str | None = None


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def combined_output(self) -> str:
        parts = [part.strip() for part in (self.stdout, self.stderr) if part.strip()]
        return "\n".join(parts)


@dataclass(frozen=True)
class ParsedTailscaleStatus:
    backend_state: str
    online: bool
    dns_name: str | None
    https_url: str | None
    tailnet_name: str | None
    account_name: str | None
    auth_url: str | None
    https_capable: bool
    funnel_capable: bool
    health: tuple[str, ...]


@dataclass(frozen=True)
class ParsedServeStatus:
    serve_enabled: bool = False
    funnel_enabled: bool = False
    conflict_target: str | None = None


def detect_platform(platform_name: str | None = None) -> TailscalePlatform:
    raw = (platform_name if platform_name is not None else sys.platform).lower()
    if raw.startswith("win") or raw == "nt":
        return "windows"
    if raw.startswith("linux"):
        return "linux"
    if raw == "darwin" or raw.startswith("mac"):
        return "macos"
    return "other"


def download_url_for_platform(platform_name: str | None = None) -> str:
    return TAILSCALE_DOWNLOAD_URLS[detect_platform(platform_name)]


def subprocess_kwargs_for_platform(platform_name: str | None = None) -> dict[str, Any]:
    if detect_platform(platform_name) == "windows":
        return {"creationflags": CREATE_NO_WINDOW}
    return {}


def standard_tailscale_paths(
    *,
    platform_name: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    plat = detect_platform(platform_name)
    environ = env if env is not None else os.environ
    if plat == "windows":
        # Windows environment keys are case-insensitive; normalize lookup.
        lower_env = {k.lower(): v for k, v in environ.items() if v}
        pf = lower_env.get("programfiles") or r"C:\Program Files"
        pf86 = lower_env.get("programfiles(x86)") or r"C:\Program Files (x86)"
        local_app_data = lower_env.get("localappdata")
        candidates = [
            ntpath.join(pf, "Tailscale", "tailscale.exe"),
            ntpath.join(pf86, "Tailscale", "tailscale.exe"),
            ntpath.join(pf, "Tailscale IPN", "tailscale.exe"),
            ntpath.join(pf86, "Tailscale IPN", "tailscale.exe"),
        ]
        if local_app_data:
            candidates.insert(
                2, ntpath.join(local_app_data, "Tailscale", "tailscale.exe")
            )
        return _dedupe_preserving_order(candidates)
    if plat == "macos":
        return [
            "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
            "/opt/homebrew/bin/tailscale",
            "/usr/local/bin/tailscale",
        ]
    return [
        "/usr/bin/tailscale",
        "/usr/local/bin/tailscale",
        "/snap/bin/tailscale",
        "/sbin/tailscale",
        "/usr/sbin/tailscale",
    ]


def _dedupe_preserving_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def find_tailscale_binary(
    *,
    platform_name: str | None = None,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] | None = None,
    is_file: Callable[[str], bool] | None = None,
) -> str | None:
    """Locate the ``tailscale`` binary via env override, PATH, or standard install folders."""
    plat = detect_platform(platform_name)
    environ = env if env is not None else os.environ
    file_check = is_file if is_file is not None else os.path.isfile
    which_fn = which if which is not None else shutil.which

    override = (environ.get("KADAN_TAILSCALE_BIN") or "").strip()
    if override:
        return override if file_check(override) else None

    names = ("tailscale.exe", "tailscale") if plat == "windows" else ("tailscale",)
    for name in names:
        found = which_fn(name)
        if found:
            return found

    for candidate in standard_tailscale_paths(platform_name=plat, env=environ):
        if file_check(candidate):
            return candidate
    return None


def extract_tailscale_url(text: str | None) -> str | None:
    """Extract the first valid https://login.tailscale.com/... URL from CLI output."""
    if not text:
        return None
    for match in _TAILSCALE_URL_RE.finditer(text):
        raw = match.group(0).rstrip(".,);:]'\"")
        parsed = urlsplit(raw)
        if (
            parsed.scheme == "https"
            and (parsed.hostname or "").lower() == "login.tailscale.com"
            and not parsed.username
            and not parsed.password
        ):
            return raw
    return None


def classify_tailscale_url(
    url: str | None,
) -> Literal["login", "funnel", "https", "approval", "other"] | None:
    if not url:
        return None
    path = (urlsplit(url).path or "").lower()
    if path.startswith("/f/funnel"):
        return "funnel"
    if path.startswith(("/f/serve", "/f/https")) or "/admin/dns" in path:
        return "https"
    if path.startswith("/a/"):
        return "login"
    if "/admin/machines" in path:
        return "approval"
    return "other"


def classify_cli_error(
    output: str,
) -> tuple[str, str, str | None, TailscaleActivationKind | None]:
    """Translate raw Tailscale CLI errors into plain-language user guidance."""
    lower = (output or "").lower()
    url = extract_tailscale_url(output)
    url_kind = classify_tailscale_url(url)

    if (
        url_kind == "funnel"
        or "funnel is not enabled" in lower
        or "funnel not available" in lower
        or "enable funnel" in lower
        or "not allowed to use funnel" in lower
    ):
        return (
            "funnel_not_enabled",
            (
                "Public sharing needs to be turned on once in your Tailscale account. "
                "Open Tailscale below to enable it, then come back and click Try again."
            ),
            url,
            "funnel",
        )

    if (
        url_kind == "https"
        or "https is not enabled" in lower
        or "https certs" in lower
        or "magicdns" in lower
        or "serve is not enabled" in lower
        or "enable https" in lower
    ):
        return (
            "https_not_enabled",
            (
                "Private HTTPS addresses need to be turned on once in your Tailscale account. "
                "Open Tailscale below to enable HTTPS, then come back and click Try again."
            ),
            url or TAILSCALE_DNS_SETTINGS_URL,
            "https",
        )

    if (
        "access denied" in lower
        or "must be run as root" in lower
        or "permission denied" in lower
        or "operation not permitted" in lower
        or "--operator" in lower
    ):
        return (
            "permission_denied",
            (
                "Tailscale didn't allow Kadan to change sharing settings on this computer. "
                "Check that your account can manage Tailscale here, or turn on sharing in "
                "the Tailscale app and click Check again."
            ),
            None,
            None,
        )

    if (
        "failed to connect to local tailscaled" in lower
        or "service is not running" in lower
        or "tailscale service" in lower
        or "connectex" in lower
        or "cannot connect" in lower
        or "is tailscaled running" in lower
        or ("tailscaled" in lower and "no such file or directory" in lower)
        or ("daemon" in lower and "not running" in lower)
    ):
        return (
            "service_stopped",
            (
                "Tailscale is installed, but it isn't running yet. "
                "Open the Tailscale app on this computer and click Check again."
            ),
            None,
            None,
        )

    if "not logged in" in lower or "logged out" in lower or "needs login" in lower:
        return (
            "needs_login",
            "Sign in to Tailscale first before turning on remote access.",
            url if url_kind == "login" else None,
            None,
        )

    return (
        "tailscale_error",
        "Kadan couldn't finish updating Tailscale right now. Check that Tailscale is open and connected, then try again.",
        url,
        url_kind if url_kind in ("funnel", "https", "approval") else None,
    )


def _normalize_dns_name(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().rstrip(".").lower()
    if not cleaned or " " in cleaned or "/" in cleaned:
        return None
    return cleaned


def _extract_funnel_capable(self_node: Mapping[str, Any]) -> bool:
    caps = self_node.get("Capabilities")
    if isinstance(caps, list):
        for item in caps:
            if isinstance(item, str) and "funnel" in item.lower():
                return True
    cap_map = self_node.get("CapMap")
    if isinstance(cap_map, Mapping):
        for key in cap_map:
            if isinstance(key, str) and "funnel" in key.lower():
                return True
    return False


def parse_tailscale_status_json(raw: Mapping[str, Any]) -> ParsedTailscaleStatus:
    """Parse ``tailscale status --json`` output into a normalized structure."""
    backend_state = str(raw.get("BackendState") or "NoState").strip() or "NoState"
    self_node = raw.get("Self")
    self_map = self_node if isinstance(self_node, Mapping) else {}

    dns_name = _normalize_dns_name(self_map.get("DNSName"))
    https_url = f"https://{dns_name}" if dns_name else None
    online = bool(self_map.get("Online", False))

    tailnet = raw.get("CurrentTailnet")
    tailnet_map = tailnet if isinstance(tailnet, Mapping) else {}
    tailnet_name_raw = tailnet_map.get("Name")
    tailnet_name = (
        tailnet_name_raw.strip()
        if isinstance(tailnet_name_raw, str) and tailnet_name_raw.strip()
        else None
    )

    account_name: str | None = None
    users = raw.get("User")
    user_id = self_map.get("UserID")
    if isinstance(users, Mapping) and user_id is not None:
        user_entry = users.get(str(user_id)) or users.get(user_id)
        if isinstance(user_entry, Mapping):
            login_name = user_entry.get("LoginName")
            display_name = user_entry.get("DisplayName")
            if isinstance(login_name, str) and login_name.strip():
                account_name = login_name.strip()
            elif isinstance(display_name, str) and display_name.strip():
                account_name = display_name.strip()

    auth_url_raw = raw.get("AuthURL")
    auth_url = (
        extract_tailscale_url(auth_url_raw)
        if isinstance(auth_url_raw, str) and auth_url_raw.strip()
        else None
    )

    cert_domains = raw.get("CertDomains")
    https_capable = False
    if isinstance(cert_domains, list):
        normalized_certs = [
            d for d in (_normalize_dns_name(item) for item in cert_domains) if d
        ]
        if normalized_certs:
            https_capable = (
                dns_name is None
                or dns_name in normalized_certs
                or bool(normalized_certs)
            )

    funnel_capable = _extract_funnel_capable(self_map)

    health_raw = raw.get("Health")
    health = tuple(
        item.strip()
        for item in (health_raw if isinstance(health_raw, list) else [])
        if isinstance(item, str) and item.strip()
    )

    return ParsedTailscaleStatus(
        backend_state=backend_state,
        online=online,
        dns_name=dns_name,
        https_url=https_url,
        tailnet_name=tailnet_name,
        account_name=account_name,
        auth_url=auth_url,
        https_capable=https_capable,
        funnel_capable=funnel_capable,
        health=health,
    )


def _proxy_matches_port(proxy_target: str, target_port: int) -> bool:
    raw = (proxy_target or "").strip()
    if not raw:
        return False
    # Tailscale sometimes reports a bare port ("8000") or host:port ("127.0.0.1:8000").
    if raw.isdigit():
        return int(raw) == target_port
    candidate = raw if "://" in raw else f"http://{raw}"
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port is None:
        port = 443 if parsed.scheme.lower() == "https" else 80
    path = parsed.path.rstrip("/")
    return port == target_port and path in {"", "/"}


def _host_port_key_port(key: str) -> int | None:
    cleaned = key.strip()
    if ":" not in cleaned:
        return None
    _, _, port_text = cleaned.rpartition(":")
    return int(port_text) if port_text.isdigit() else None


def _allow_funnel_for_key(
    allow_funnel: Mapping[str, Any],
    web_key: str,
    dns_name: str | None,
) -> bool:
    candidates = {web_key.lower()}
    if dns_name:
        candidates.add(f"{dns_name.lower()}:443")
    candidates.add("${ts_cert_domain}:443")
    for key, allowed in allow_funnel.items():
        if not isinstance(key, str):
            continue
        if key.lower() in candidates and bool(allowed):
            return True
    return False


def parse_serve_status_json(
    raw: Mapping[str, Any] | None,
    *,
    target_port: int,
    dns_name: str | None = None,
) -> ParsedServeStatus:
    """Parse ``tailscale serve status --json`` output for Kadan's active port."""
    if not isinstance(raw, Mapping):
        return ParsedServeStatus()

    web = raw.get("Web")
    allow_funnel = raw.get("AllowFunnel")
    allow_map = allow_funnel if isinstance(allow_funnel, Mapping) else {}
    if not isinstance(web, Mapping):
        return ParsedServeStatus()

    conflict_target: str | None = None
    for web_key, entry in web.items():
        if not isinstance(web_key, str) or not isinstance(entry, Mapping):
            continue
        if _host_port_key_port(web_key) != 443:
            continue
        if dns_name:
            host_part = web_key.rpartition(":")[0].rstrip(".").lower()
            if host_part not in {dns_name.lower(), "${ts_cert_domain}"}:
                continue
        handlers = entry.get("Handlers")
        if not isinstance(handlers, Mapping):
            continue
        root_handler = handlers.get("/")
        if not isinstance(root_handler, Mapping):
            continue
        proxy = root_handler.get("Proxy")
        if isinstance(proxy, str) and proxy.strip():
            if _proxy_matches_port(proxy, target_port):
                funnel_on = _allow_funnel_for_key(allow_map, web_key, dns_name)
                return ParsedServeStatus(
                    serve_enabled=True,
                    funnel_enabled=funnel_on,
                    conflict_target=None,
                )
            conflict_target = proxy.strip()
        else:
            conflict_target = "another local service"

    return ParsedServeStatus(
        serve_enabled=False,
        funnel_enabled=False,
        conflict_target=conflict_target,
    )


def _status_message(
    *,
    state: TailscaleConnectionState,
    serve_enabled: bool,
    funnel_enabled: bool,
    conflict_target: str | None,
    https_url: str | None,
) -> str:
    if state == "not_installed":
        return (
            "Install Tailscale on this computer to get a private HTTPS address "
            "for your devices and external apps."
        )
    if state == "service_stopped":
        return (
            "Tailscale is installed, but it isn't running yet. "
            "Open the Tailscale app on this computer and click Check again."
        )
    if state == "needs_login":
        return "Sign in to your Tailscale account to connect this computer."
    if state == "needs_approval":
        return (
            "This computer is waiting for approval in your Tailscale account. "
            "Approve it in Tailscale, then click Check again."
        )
    if state == "stopped":
        return "Tailscale is paused on this computer. Click Connect Tailscale to turn it back on."
    if state == "starting":
        return "Tailscale is connecting. Wait a moment and click Check again."
    if state == "connected":
        if funnel_enabled and https_url:
            return (
                "Remote access and public link for external apps are active. "
                "Your own devices can open Kadan with your password, while external apps "
                "can only reach Group Chat."
            )
        if serve_enabled and https_url:
            return (
                "Private remote access is active for your own Tailscale devices. "
                "Turn on the public link if you want cloud apps like ChatGPT to reach Group Chat."
            )
        if conflict_target:
            return (
                "Tailscale is connected, but another app on this computer is already using "
                "its main HTTPS address. Turning on Kadan remote access will switch it to Kadan."
            )
        return "Tailscale is connected. Turn on remote access below to get your Kadan HTTPS address."
    return "Could not read Tailscale status right now. Click Check again."


async def _default_run_command(
    argv: Sequence[str],
    *,
    timeout: float,
    platform_name: str | None = None,
) -> CommandResult:
    kwargs = subprocess_kwargs_for_platform(platform_name)
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **kwargs,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError, OSError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.communicate(), timeout=2.0)
        return CommandResult(returncode=-1, stdout="", stderr="", timed_out=True)

    return CommandResult(
        returncode=proc.returncode if proc.returncode is not None else -1,
        stdout=stdout_b[:MAX_CLI_OUTPUT_BYTES].decode("utf-8", errors="replace"),
        stderr=stderr_b[:MAX_CLI_OUTPUT_BYTES].decode("utf-8", errors="replace"),
        timed_out=False,
    )


async def _default_run_until_url_or_exit(
    argv: Sequence[str],
    *,
    timeout: float,
    platform_name: str | None = None,
    keep_alive_on_url: bool = False,
) -> tuple[CommandResult, str | None, asyncio.subprocess.Process | None]:
    """Run a Tailscale CLI command that may print a browser URL and block waiting."""
    kwargs = subprocess_kwargs_for_platform(platform_name)
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **kwargs,
    )

    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []
    found_url: str | None = None
    url_event = asyncio.Event()

    async def _pump(stream: asyncio.StreamReader | None, target: list[str]) -> None:
        nonlocal found_url
        if stream is None:
            return
        total = 0
        while True:
            line_b = await stream.readline()
            if not line_b:
                break
            total += len(line_b)
            if total <= MAX_CLI_OUTPUT_BYTES:
                line = line_b.decode("utf-8", errors="replace")
                target.append(line)
                if found_url is None:
                    candidate = extract_tailscale_url(line)
                    if candidate:
                        found_url = candidate
                        url_event.set()

    pump_out = asyncio.create_task(_pump(proc.stdout, stdout_chunks))
    pump_err = asyncio.create_task(_pump(proc.stderr, stderr_chunks))
    wait_proc = asyncio.create_task(proc.wait())
    wait_url = asyncio.create_task(url_event.wait())

    try:
        done, _ = await asyncio.wait(
            {wait_proc, wait_url},
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if wait_url in done and found_url:
            if keep_alive_on_url:
                wait_proc.cancel()
                return (
                    CommandResult(
                        returncode=0,
                        stdout="".join(stdout_chunks),
                        stderr="".join(stderr_chunks),
                    ),
                    found_url,
                    proc,
                )
            with contextlib.suppress(ProcessLookupError, OSError):
                proc.terminate()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError, OSError):
                    proc.kill()
            for task in (pump_out, pump_err):
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(task, timeout=1.0)
            return (
                CommandResult(
                    returncode=proc.returncode if proc.returncode is not None else 1,
                    stdout="".join(stdout_chunks),
                    stderr="".join(stderr_chunks),
                ),
                found_url,
                None,
            )

        if wait_proc in done:
            await asyncio.gather(pump_out, pump_err, return_exceptions=True)
            result = CommandResult(
                returncode=proc.returncode if proc.returncode is not None else -1,
                stdout="".join(stdout_chunks),
                stderr="".join(stderr_chunks),
            )
            return (
                result,
                found_url or extract_tailscale_url(result.combined_output),
                None,
            )

        # Timed out without exit or URL.
        with contextlib.suppress(ProcessLookupError, OSError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        for task in (pump_out, pump_err):
            task.cancel()
        return (
            CommandResult(
                returncode=-1,
                stdout="".join(stdout_chunks),
                stderr="".join(stderr_chunks),
                timed_out=True,
            ),
            found_url,
            None,
        )
    finally:
        for task in (wait_url,):
            if not task.done():
                task.cancel()
        if not keep_alive_on_url or found_url is None:
            for task in (wait_proc, pump_out, pump_err):
                if not task.done():
                    task.cancel()


class TailscaleManager:
    """Manages local Tailscale inspection, sign-in, and Serve/Funnel routing."""

    def __init__(
        self,
        *,
        platform_name: str | None = None,
        find_binary: Callable[[], str | None] | None = None,
        run_command: Callable[..., Any] | None = None,
        run_streaming: Callable[..., Any] | None = None,
    ):
        self._platform = detect_platform(platform_name)
        self._find_binary = find_binary
        self._run_command = run_command or _default_run_command
        self._run_streaming = run_streaming or _default_run_until_url_or_exit
        self._lock = asyncio.Lock()
        self._login_proc: asyncio.subprocess.Process | None = None
        self._login_reaper: asyncio.Task[None] | None = None
        self._login_auth_url: str | None = None
        self._cached_status: tuple[float, int, TailscaleStatus] | None = None

    def invalidate_cache(self) -> None:
        self._cached_status = None

    def _record_status(
        self, target_port: int, result: TailscaleStatus
    ) -> TailscaleStatus:
        self._cached_status = (time.monotonic(), target_port, result)
        return result

    async def cached_status(
        self, *, target_port: int, max_age_seconds: float = 5.0
    ) -> TailscaleStatus:
        cached = self._cached_status
        if (
            cached is not None
            and cached[1] == target_port
            and (time.monotonic() - cached[0]) < max_age_seconds
        ):
            return cached[2]
        return await self.status(target_port=target_port)

    def _binary(self) -> str | None:
        if self._find_binary is not None:
            return self._find_binary()
        return find_tailscale_binary(platform_name=self._platform)

    async def _cleanup_login_proc(self) -> None:
        reaper = self._login_reaper
        self._login_reaper = None
        if reaper is not None and not reaper.done():
            reaper.cancel()
        proc = self._login_proc
        self._login_proc = None
        self._login_auth_url = None
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError, OSError):
                proc.terminate()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError, OSError):
                    proc.kill()

    def _track_login_proc(
        self, proc: asyncio.subprocess.Process | None, auth_url: str
    ) -> None:
        self._login_proc = proc
        self._login_auth_url = auth_url
        if proc is None:
            return

        async def _reap() -> None:
            try:
                await asyncio.wait_for(
                    proc.wait(), timeout=LOGIN_BACKGROUND_TTL_SECONDS
                )
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError, OSError):
                    proc.terminate()
            except asyncio.CancelledError:
                return
            finally:
                if self._login_proc is proc:
                    self._login_proc = None

        self._login_reaper = asyncio.create_task(_reap())

    async def close(self) -> None:
        await self._cleanup_login_proc()

    async def _run(
        self, binary: str, args: Sequence[str], *, timeout: float
    ) -> CommandResult:
        try:
            return await self._run_command(
                [binary, *args], timeout=timeout, platform_name=self._platform
            )
        except FileNotFoundError:
            return CommandResult(
                returncode=127, stdout="", stderr="tailscale not found"
            )
        except OSError as error:
            return CommandResult(returncode=1, stdout="", stderr=str(error))

    async def _run_interactive(
        self,
        binary: str,
        args: Sequence[str],
        *,
        timeout: float,
        keep_alive_on_url: bool = False,
    ) -> tuple[CommandResult, str | None, asyncio.subprocess.Process | None]:
        try:
            return await self._run_streaming(
                [binary, *args],
                timeout=timeout,
                platform_name=self._platform,
                keep_alive_on_url=keep_alive_on_url,
            )
        except FileNotFoundError:
            return (
                CommandResult(returncode=127, stdout="", stderr="tailscale not found"),
                None,
                None,
            )
        except OSError as error:
            return CommandResult(returncode=1, stdout="", stderr=str(error)), None, None

    async def status(self, *, target_port: int) -> TailscaleStatus:
        result = await self._inspect_status(target_port=target_port)
        return self._record_status(target_port, result)

    async def _inspect_status(self, *, target_port: int) -> TailscaleStatus:
        download_url = download_url_for_platform(self._platform)
        binary = self._binary()
        if not binary:
            return TailscaleStatus(
                installed=False,
                platform=self._platform,
                state="not_installed",
                target_port=target_port,
                download_url=download_url,
                message=_status_message(
                    state="not_installed",
                    serve_enabled=False,
                    funnel_enabled=False,
                    conflict_target=None,
                    https_url=None,
                ),
            )

        res = await self._run(
            binary, ["status", "--json"], timeout=STATUS_TIMEOUT_SECONDS
        )
        raw_status: Mapping[str, Any] | None = None
        if res.stdout.strip():
            with contextlib.suppress(ValueError, TypeError):
                parsed_json = json.loads(res.stdout)
                if isinstance(parsed_json, Mapping):
                    raw_status = parsed_json

        if raw_status is None:
            if res.timed_out:
                return TailscaleStatus(
                    installed=True,
                    platform=self._platform,
                    state="error",
                    target_port=target_port,
                    download_url=download_url,
                    error_code="timeout",
                    message="Tailscale took too long to respond. Check that the Tailscale app is running and click Check again.",
                )
            code, msg, act_url, act_kind = classify_cli_error(res.combined_output)
            conn_state: TailscaleConnectionState = (
                "service_stopped"
                if code == "service_stopped"
                else ("needs_login" if code == "needs_login" else "error")
            )
            return TailscaleStatus(
                installed=True,
                platform=self._platform,
                state=conn_state,
                target_port=target_port,
                download_url=download_url,
                activation_url=act_url,
                activation_kind=act_kind,
                permission_denied=(code == "permission_denied"),
                error_code=code,
                message=msg,
            )

        parsed = parse_tailscale_status_json(raw_status)
        backend = parsed.backend_state
        if backend == "Running":
            await self._cleanup_login_proc()
            state: TailscaleConnectionState = "connected"
        elif backend == "NeedsLogin":
            state = "needs_login"
        elif backend == "NeedsMachineAuth":
            state = "needs_approval"
        elif backend == "Stopped":
            state = "stopped"
        elif backend == "Starting":
            state = "starting"
        elif backend == "NoState":
            state = "service_stopped"
        else:
            state = "error"

        serve_info = ParsedServeStatus()
        permission_denied = False
        if state == "connected":
            serve_res = await self._run(
                binary, ["serve", "status", "--json"], timeout=STATUS_TIMEOUT_SECONDS
            )
            if serve_res.returncode == 0 and serve_res.stdout.strip():
                with contextlib.suppress(ValueError, TypeError):
                    serve_json = json.loads(serve_res.stdout)
                    if isinstance(serve_json, Mapping):
                        serve_info = parse_serve_status_json(
                            serve_json,
                            target_port=target_port,
                            dns_name=parsed.dns_name,
                        )
            elif serve_res.returncode != 0 and serve_res.combined_output:
                code, _, _, _ = classify_cli_error(serve_res.combined_output)
                if code == "permission_denied":
                    permission_denied = True

        sharing_mode: TailscaleSharingMode = (
            "funnel"
            if serve_info.funnel_enabled
            else ("tailnet" if serve_info.serve_enabled else "off")
        )
        effective_auth_url = parsed.auth_url or (
            self._login_auth_url if state in {"needs_login", "stopped"} else None
        )
        activation_url = TAILSCALE_MACHINES_URL if state == "needs_approval" else None
        activation_kind: TailscaleActivationKind | None = (
            "approval" if state == "needs_approval" else None
        )

        return TailscaleStatus(
            installed=True,
            platform=self._platform,
            state=state,
            backend_state=backend,
            online=parsed.online,
            dns_name=parsed.dns_name,
            https_url=parsed.https_url,
            tailnet_name=parsed.tailnet_name,
            account_name=parsed.account_name,
            auth_url=effective_auth_url,
            https_capable=parsed.https_capable,
            funnel_capable=parsed.funnel_capable,
            serve_enabled=serve_info.serve_enabled,
            funnel_enabled=serve_info.funnel_enabled,
            sharing_mode=sharing_mode,
            target_port=target_port,
            conflict_target=serve_info.conflict_target,
            activation_url=activation_url,
            activation_kind=activation_kind,
            download_url=download_url,
            permission_denied=permission_denied,
            message=_status_message(
                state=state,
                serve_enabled=serve_info.serve_enabled,
                funnel_enabled=serve_info.funnel_enabled,
                conflict_target=serve_info.conflict_target,
                https_url=parsed.https_url,
            ),
        )

    async def start_login(self, *, target_port: int) -> TailscaleActionResult:
        """Start Tailscale sign-in or reconnect a paused Tailscale client."""
        async with self._lock:
            self.invalidate_cache()
            current = await self.status(target_port=target_port)
            if not current.installed:
                return TailscaleActionResult(
                    ok=False,
                    status=current,
                    message="Install Tailscale first, then click Check again.",
                    error_code="not_installed",
                )
            if current.state == "service_stopped":
                return TailscaleActionResult(
                    ok=False,
                    status=current,
                    message=current.message,
                    error_code="service_stopped",
                )
            if current.state == "connected":
                return TailscaleActionResult(
                    ok=True,
                    status=current,
                    message="Tailscale is already connected.",
                )
            if current.auth_url and current.state == "needs_login":
                return TailscaleActionResult(
                    ok=True,
                    status=current,
                    auth_url=current.auth_url,
                    message="Finish signing in to Tailscale in your browser, then return here.",
                )

            binary = self._binary()
            assert binary is not None
            await self._cleanup_login_proc()

            res, found_url, live_proc = await self._run_interactive(
                binary,
                ["up", "--timeout=5m"],
                timeout=LOGIN_URL_WAIT_SECONDS,
                keep_alive_on_url=True,
            )
            if found_url:
                self._track_login_proc(live_proc, found_url)
                refreshed = await self.status(target_port=target_port)
                if refreshed.auth_url is None:
                    refreshed = refreshed.model_copy(update={"auth_url": found_url})
                return TailscaleActionResult(
                    ok=True,
                    status=refreshed,
                    auth_url=found_url,
                    message="Finish signing in to Tailscale in your browser, then return here.",
                )

            refreshed = await self.status(target_port=target_port)
            if refreshed.state == "connected":
                return TailscaleActionResult(
                    ok=True,
                    status=refreshed,
                    message="Tailscale is connected.",
                )
            if refreshed.auth_url:
                return TailscaleActionResult(
                    ok=True,
                    status=refreshed,
                    auth_url=refreshed.auth_url,
                    message="Finish signing in to Tailscale in your browser, then return here.",
                )

            code, msg, act_url, act_kind = classify_cli_error(res.combined_output)
            if res.timed_out:
                code = "login_timeout"
                msg = (
                    "Tailscale didn't provide a sign-in link in time. "
                    "Open the Tailscale app on this computer to sign in, then click Check again."
                )
            return TailscaleActionResult(
                ok=False,
                status=refreshed.model_copy(
                    update={
                        "activation_url": act_url or refreshed.activation_url,
                        "activation_kind": act_kind or refreshed.activation_kind,
                        "permission_denied": refreshed.permission_denied
                        or (code == "permission_denied"),
                        "error_code": code,
                    }
                ),
                activation_url=act_url,
                activation_kind=act_kind,
                message=msg,
                error_code=code,
            )

    async def _run_serve_or_funnel(
        self,
        binary: str,
        subcommand: Literal["serve", "funnel"],
        target_port: int,
    ) -> tuple[CommandResult, str | None]:
        target = f"http://127.0.0.1:{target_port}"
        args = [subcommand, "--bg", "--https=443", "--yes", target]
        res, url, _ = await self._run_interactive(
            binary, args, timeout=ACTION_TIMEOUT_SECONDS, keep_alive_on_url=False
        )
        if (
            res.returncode != 0
            and url is None
            and "flag provided but not defined" in res.combined_output.lower()
            and "yes" in res.combined_output.lower()
        ):
            # Older Tailscale versions do not accept --yes on serve/funnel.
            fallback_args = [subcommand, "--bg", "--https=443", target]
            res, url, _ = await self._run_interactive(
                binary,
                fallback_args,
                timeout=ACTION_TIMEOUT_SECONDS,
                keep_alive_on_url=False,
            )
        return res, url

    async def set_sharing(
        self, *, mode: TailscaleSharingMode, target_port: int
    ) -> TailscaleActionResult:
        """Enable private Tailnet HTTPS, public Funnel, or turn off Tailscale sharing."""
        async with self._lock:
            self.invalidate_cache()
            current = await self.status(target_port=target_port)
            if not current.installed:
                return TailscaleActionResult(
                    ok=False,
                    status=current,
                    message="Install Tailscale first, then click Check again.",
                    error_code="not_installed",
                )
            if current.state != "connected":
                return TailscaleActionResult(
                    ok=False,
                    status=current,
                    message=current.message,
                    error_code=current.state,
                )

            binary = self._binary()
            assert binary is not None

            if mode == "off":
                if current.funnel_enabled:
                    await self._run(
                        binary,
                        ["funnel", "--https=443", "off"],
                        timeout=ACTION_TIMEOUT_SECONDS,
                    )
                if current.serve_enabled or current.funnel_enabled:
                    off_res = await self._run(
                        binary,
                        ["serve", "--https=443", "off"],
                        timeout=ACTION_TIMEOUT_SECONDS,
                    )
                    if off_res.returncode != 0:
                        code, msg, act_url, act_kind = classify_cli_error(
                            off_res.combined_output
                        )
                        if code == "permission_denied":
                            refreshed = await self.status(target_port=target_port)
                            return TailscaleActionResult(
                                ok=False,
                                status=refreshed.model_copy(
                                    update={
                                        "permission_denied": True,
                                        "error_code": code,
                                    }
                                ),
                                activation_url=act_url,
                                activation_kind=act_kind,
                                message=msg,
                                error_code=code,
                            )
                refreshed = await self.status(target_port=target_port)
                if refreshed.serve_enabled or refreshed.funnel_enabled:
                    reset_res = await self._run(
                        binary, ["serve", "reset"], timeout=ACTION_TIMEOUT_SECONDS
                    )
                    refreshed = await self.status(target_port=target_port)
                    if refreshed.serve_enabled or refreshed.funnel_enabled:
                        code, msg, act_url, act_kind = classify_cli_error(
                            reset_res.combined_output
                        )
                        return TailscaleActionResult(
                            ok=False,
                            status=refreshed,
                            activation_url=act_url,
                            activation_kind=act_kind,
                            message=msg,
                            error_code=code,
                        )
                return TailscaleActionResult(
                    ok=True,
                    status=refreshed,
                    message="Remote Tailscale sharing is turned off.",
                )

            if mode == "tailnet":
                if current.funnel_enabled:
                    await self._run(
                        binary,
                        ["funnel", "--https=443", "off"],
                        timeout=ACTION_TIMEOUT_SECONDS,
                    )
                res, url = await self._run_serve_or_funnel(binary, "serve", target_port)
                refreshed = await self.status(target_port=target_port)
                if url and not refreshed.serve_enabled:
                    code, msg, act_url, act_kind = classify_cli_error(
                        res.combined_output or url
                    )
                    return TailscaleActionResult(
                        ok=False,
                        status=refreshed.model_copy(
                            update={
                                "activation_url": act_url or url,
                                "activation_kind": act_kind or "https",
                                "error_code": code,
                            }
                        ),
                        activation_url=act_url or url,
                        activation_kind=act_kind or "https",
                        message=msg,
                        error_code=code,
                    )
                if refreshed.funnel_enabled:
                    # Fallback for older Tailscale CLIs where funnel --https=443 off did not clear Funnel.
                    await self._run(
                        binary, ["funnel", "reset"], timeout=ACTION_TIMEOUT_SECONDS
                    )
                    res, url = await self._run_serve_or_funnel(
                        binary, "serve", target_port
                    )
                    refreshed = await self.status(target_port=target_port)
                if res.returncode != 0 or not refreshed.serve_enabled:
                    code, msg, act_url, act_kind = classify_cli_error(
                        res.combined_output
                    )
                    return TailscaleActionResult(
                        ok=False,
                        status=refreshed.model_copy(
                            update={
                                "activation_url": act_url or url,
                                "activation_kind": act_kind,
                                "permission_denied": refreshed.permission_denied
                                or (code == "permission_denied"),
                                "error_code": code,
                            }
                        ),
                        activation_url=act_url or url,
                        activation_kind=act_kind,
                        message=msg,
                        error_code=code,
                    )
                return TailscaleActionResult(
                    ok=True,
                    status=refreshed,
                    message=(
                        f"Private remote access is turned on at {refreshed.https_url}."
                        if refreshed.https_url
                        else "Private remote access is turned on."
                    ),
                )

            # mode == "funnel"
            res, url = await self._run_serve_or_funnel(binary, "funnel", target_port)
            refreshed = await self.status(target_port=target_port)
            if url and not refreshed.funnel_enabled:
                code, msg, act_url, act_kind = classify_cli_error(
                    res.combined_output or url
                )
                return TailscaleActionResult(
                    ok=False,
                    status=refreshed.model_copy(
                        update={
                            "activation_url": act_url or url,
                            "activation_kind": act_kind or "funnel",
                            "error_code": code,
                        }
                    ),
                    activation_url=act_url or url,
                    activation_kind=act_kind or "funnel",
                    message=msg,
                    error_code=code,
                )
            if res.returncode != 0 or not refreshed.funnel_enabled:
                code, msg, act_url, act_kind = classify_cli_error(res.combined_output)
                return TailscaleActionResult(
                    ok=False,
                    status=refreshed.model_copy(
                        update={
                            "activation_url": act_url or url,
                            "activation_kind": act_kind,
                            "permission_denied": refreshed.permission_denied
                            or (code == "permission_denied"),
                            "error_code": code,
                        }
                    ),
                    activation_url=act_url or url,
                    activation_kind=act_kind,
                    message=msg,
                    error_code=code,
                )
            return TailscaleActionResult(
                ok=True,
                status=refreshed,
                message=(
                    f"Public link for external apps is active at {refreshed.https_url}."
                    if refreshed.https_url
                    else "Public link for external apps is active."
                ),
            )
