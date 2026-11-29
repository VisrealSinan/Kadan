"""Unit tests for Tailscale discovery, status/Funnel control, and Kadan remote-access routes."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from typing import Any

import httpx
from fastapi.testclient import TestClient

from kadan.api.config import Settings
from kadan.api.owner_auth import hash_owner_session_token
from kadan.api.server import create_app
from kadan.api.services import LocalServices
from kadan.api.tailscale import (
    CREATE_NO_WINDOW,
    CommandResult,
    TailscaleManager,
    classify_cli_error,
    download_url_for_platform,
    extract_tailscale_url,
    find_tailscale_binary,
    parse_serve_status_json,
    parse_tailscale_status_json,
    subprocess_kwargs_for_platform,
)


def _status_json(
    *,
    backend_state: str = "Running",
    dns_name: str = "home-pc.tail1234.ts.net.",
    online: bool = True,
    auth_url: str = "",
    cert_domains: list[str] | None = None,
    capabilities: list[str] | None = None,
    cap_map: dict[str, Any] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "BackendState": backend_state,
        "AuthURL": auth_url,
        "CertDomains": cert_domains
        if cert_domains is not None
        else ["home-pc.tail1234.ts.net"],
        "CurrentTailnet": {
            "Name": "owner@example.com",
            "MagicDNSSuffix": "tail1234.ts.net",
        },
        "Self": {
            "HostName": "home-pc",
            "DNSName": dns_name,
            "Online": online,
            "UserID": 42,
            "Capabilities": capabilities
            if capabilities is not None
            else ["https://tailscale.com/cap/funnel-ports?ports=443,8443,10000"],
            "CapMap": cap_map or {},
        },
        "User": {
            "42": {"LoginName": "owner@example.com", "DisplayName": "Owner"},
        },
        "Health": [],
    }
    return json.dumps(payload)


def _serve_json(
    *,
    port: int = 8000,
    host: str = "home-pc.tail1234.ts.net",
    proxy_host: str = "127.0.0.1",
    allow_funnel: bool = False,
) -> str:
    payload: dict[str, Any] = {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {
            f"{host}:443": {"Handlers": {"/": {"Proxy": f"http://{proxy_host}:{port}"}}}
        },
    }
    if allow_funnel:
        payload["AllowFunnel"] = {f"{host}:443": True}
    return json.dumps(payload)


# ── Cross-platform binary discovery & subprocess flags ────────────────────────


def test_find_tailscale_binary_windows_and_linux_paths():
    # Windows standard install path fallback when not on PATH.
    win_bin = r"C:\Program Files\Tailscale\tailscale.exe"
    found = find_tailscale_binary(
        platform_name="win32",
        env={
            "ProgramFiles": r"C:\Program Files",
            "LocalAppData": r"C:\Users\me\AppData\Local",
        },
        which=lambda _name: None,
        is_file=lambda path: path == win_bin,
    )
    assert found == win_bin

    # Windows LocalAppData fallback.
    local_bin = r"C:\Users\me\AppData\Local\Tailscale\tailscale.exe"
    assert (
        find_tailscale_binary(
            platform_name="win32",
            env={
                "ProgramFiles": r"C:\Program Files",
                "LocalAppData": r"C:\Users\me\AppData\Local",
            },
            which=lambda _name: None,
            is_file=lambda path: path == local_bin,
        )
        == local_bin
    )

    # Windows legacy Tailscale IPN folder fallback.
    ipn_bin = r"C:\Program Files\Tailscale IPN\tailscale.exe"
    assert (
        find_tailscale_binary(
            platform_name="win32",
            env={"ProgramFiles": r"C:\Program Files"},
            which=lambda _name: None,
            is_file=lambda path: path == ipn_bin,
        )
        == ipn_bin
    )

    # Linux standard path fallback.
    assert (
        find_tailscale_binary(
            platform_name="linux",
            env={},
            which=lambda _name: None,
            is_file=lambda path: path == "/snap/bin/tailscale",
        )
        == "/snap/bin/tailscale"
    )

    # Explicit KADAN_TAILSCALE_BIN override wins when present, and returns None if missing.
    assert (
        find_tailscale_binary(
            platform_name="linux",
            env={"KADAN_TAILSCALE_BIN": "/opt/custom/tailscale"},
            which=lambda _name: "/usr/bin/tailscale",
            is_file=lambda path: path == "/opt/custom/tailscale",
        )
        == "/opt/custom/tailscale"
    )
    assert (
        find_tailscale_binary(
            platform_name="linux",
            env={"KADAN_TAILSCALE_BIN": "/opt/missing/tailscale"},
            which=lambda _name: "/usr/bin/tailscale",
            is_file=lambda _path: False,
        )
        is None
    )


def test_platform_download_urls_and_no_window_flags():
    assert (
        download_url_for_platform("win32") == "https://tailscale.com/download/windows"
    )
    assert download_url_for_platform("linux") == "https://tailscale.com/download/linux"
    assert download_url_for_platform("darwin") == "https://tailscale.com/download/mac"

    assert subprocess_kwargs_for_platform("win32") == {
        "creationflags": CREATE_NO_WINDOW
    }
    assert subprocess_kwargs_for_platform("linux") == {}


# ── Status, Serve/Funnel parsing & CLI error classification ───────────────────


def test_parse_tailscale_status_and_serve_json():
    parsed = parse_tailscale_status_json(json.loads(_status_json()))
    assert parsed.backend_state == "Running"
    assert parsed.dns_name == "home-pc.tail1234.ts.net"
    assert parsed.https_url == "https://home-pc.tail1234.ts.net"
    assert parsed.account_name == "owner@example.com"
    assert parsed.https_capable is True
    assert parsed.funnel_capable is True

    # Tailnet-only Serve on localhost:8000
    serve_only = parse_serve_status_json(
        json.loads(_serve_json(port=8000, proxy_host="localhost", allow_funnel=False)),
        target_port=8000,
        dns_name="home-pc.tail1234.ts.net",
    )
    assert serve_only.serve_enabled is True
    assert serve_only.funnel_enabled is False
    assert serve_only.conflict_target is None

    # Public Funnel enabled with ${TS_CERT_DOMAIN}:443
    funnel_on = parse_serve_status_json(
        {
            "Web": {
                "${TS_CERT_DOMAIN}:443": {
                    "Handlers": {"/": {"Proxy": "http://[::1]:8123"}}
                }
            },
            "AllowFunnel": {"${TS_CERT_DOMAIN}:443": True},
        },
        target_port=8123,
        dns_name="home-pc.tail1234.ts.net",
    )
    assert funnel_on.serve_enabled is True
    assert funnel_on.funnel_enabled is True
    assert funnel_on.conflict_target is None

    # Another service owns port 443 -> reported as conflict_target
    conflict = parse_serve_status_json(
        json.loads(_serve_json(port=3000, allow_funnel=True)),
        target_port=8000,
        dns_name="home-pc.tail1234.ts.net",
    )
    assert conflict.serve_enabled is False
    assert conflict.funnel_enabled is False
    assert conflict.conflict_target == "http://127.0.0.1:3000"


def test_extract_url_and_classify_cli_errors():
    funnel_out = (
        "Funnel is not enabled on your tailnet.\n"
        "To enable, visit:\n\n"
        "         https://login.tailscale.com/f/funnel?node=n12345.\n"
    )
    assert (
        extract_tailscale_url(funnel_out)
        == "https://login.tailscale.com/f/funnel?node=n12345"
    )
    code, msg, act_url, act_kind = classify_cli_error(funnel_out)
    assert code == "funnel_not_enabled"
    assert act_kind == "funnel"
    assert act_url == "https://login.tailscale.com/f/funnel?node=n12345"
    assert "Tailscale account" in msg

    https_out = (
        "HTTPS is not enabled on your tailnet.\n"
        "To enable, visit: https://login.tailscale.com/f/serve?node=n12345\n"
    )
    code, _, act_url, act_kind = classify_cli_error(https_out)
    assert code == "https_not_enabled"
    assert act_kind == "https"
    assert act_url == "https://login.tailscale.com/f/serve?node=n12345"

    code, _, _, _ = classify_cli_error("failed to connect to local tailscaled")
    assert code == "service_stopped"

    code, _, _, _ = classify_cli_error(
        "Access denied: serve config denied (run tailscale set --operator=$USER)"
    )
    assert code == "permission_denied"

    # Untrusted URLs are ignored.
    assert extract_tailscale_url("http://login.tailscale.com/a/123") is None
    assert extract_tailscale_url("https://evil.example.com/a/123") is None


# ── TailscaleManager behavior ─────────────────────────────────────────────────


def test_tailscale_manager_login_and_sharing_flows():
    calls: list[list[str]] = []
    state = {
        "backend_state": "NeedsLogin",
        "auth_url": "",
        "serve": "{}",
        "funnel_needs_activation": False,
        "reject_yes_flag": False,
    }

    async def fake_run(argv, *, timeout, platform_name=None):
        calls.append(list(argv))
        args = argv[1:]
        if args == ["status", "--json"]:
            return CommandResult(
                0,
                _status_json(
                    backend_state=state["backend_state"],
                    auth_url=state["auth_url"],
                ),
                "",
            )
        if args == ["serve", "status", "--json"]:
            return CommandResult(0, state["serve"], "")
        if args == ["funnel", "--https=443", "off"]:
            if state["serve"] != "{}":
                state["serve"] = _serve_json(port=8000, allow_funnel=False)
            return CommandResult(0, "", "")
        if args in (["serve", "--https=443", "off"], ["serve", "reset"]):
            state["serve"] = "{}"
            return CommandResult(0, "", "")
        return CommandResult(0, "", "")

    async def fake_stream(
        argv, *, timeout, platform_name=None, keep_alive_on_url=False
    ):
        calls.append(list(argv))
        args = argv[1:]
        if args[:1] == ["up"]:
            url = "https://login.tailscale.com/a/deadbeef"
            state["auth_url"] = url
            return CommandResult(0, f"To authenticate, visit:\n{url}\n", ""), url, None
        if args[:1] in (["funnel"], ["serve"]):
            if state["reject_yes_flag"] and "--yes" in args:
                return (
                    CommandResult(2, "", "flag provided but not defined: -yes"),
                    None,
                    None,
                )
            if args[0] == "funnel" and state["funnel_needs_activation"]:
                url = "https://login.tailscale.com/f/funnel?node=n42"
                return (
                    CommandResult(
                        1,
                        f"Funnel is not enabled on your tailnet.\nTo enable, visit: {url}\n",
                        "",
                    ),
                    url,
                    None,
                )
            state["serve"] = _serve_json(port=8000, allow_funnel=(args[0] == "funnel"))
            return CommandResult(0, "Available on the internet\n", ""), None, None
        return CommandResult(1, "", "unexpected"), None, None

    manager = TailscaleManager(
        platform_name="linux",
        find_binary=lambda: "/usr/bin/tailscale",
        run_command=fake_run,
        run_streaming=fake_stream,
    )

    async def exercise():
        # 1. Start login when NeedsLogin.
        login = await manager.start_login(target_port=8000)
        assert login.ok is True
        assert login.auth_url == "https://login.tailscale.com/a/deadbeef"
        assert login.status.state == "needs_login"

        # 2. User completes login in browser -> connected.
        state["backend_state"] = "Running"
        state["auth_url"] = ""
        connected = await manager.status(target_port=8000)
        assert connected.state == "connected"
        assert connected.https_url == "https://home-pc.tail1234.ts.net"
        assert connected.sharing_mode == "off"

        # 3. Funnel not enabled on tailnet -> returns activation URL cleanly.
        state["funnel_needs_activation"] = True
        blocked = await manager.set_sharing(mode="funnel", target_port=8000)
        assert blocked.ok is False
        assert blocked.error_code == "funnel_not_enabled"
        assert blocked.activation_kind == "funnel"
        assert blocked.activation_url == "https://login.tailscale.com/f/funnel?node=n42"

        # 4. After enabling Funnel in account + older CLI without --yes -> succeeds via fallback.
        state["funnel_needs_activation"] = False
        state["reject_yes_flag"] = True
        enabled = await manager.set_sharing(mode="funnel", target_port=8000)
        assert enabled.ok is True
        assert enabled.status.funnel_enabled is True
        assert enabled.status.sharing_mode == "funnel"

        # 5. Switch from Funnel to private Tailnet-only.
        state["reject_yes_flag"] = False
        private_res = await manager.set_sharing(mode="tailnet", target_port=8000)
        assert private_res.ok is True
        assert private_res.status.serve_enabled is True
        assert private_res.status.funnel_enabled is False
        assert private_res.status.sharing_mode == "tailnet"

        # 6. Turn off sharing completely.
        off_res = await manager.set_sharing(mode="off", target_port=8000)
        assert off_res.ok is True
        assert off_res.status.serve_enabled is False
        assert off_res.status.funnel_enabled is False
        assert off_res.status.sharing_mode == "off"

    asyncio.run(exercise())


# ── Kadan API routes & Group Chat auto-saved public URL integration ───────────


class FakeTsuchiForRemoteAccess:
    def __init__(self, *, owner_configured: bool = False):
        self.owner_configured = owner_configured
        self.session_token = "kdn_own_valid_remote_session_token"
        self.session_hash = hash_owner_session_token(self.session_token)
        self.remote_access: dict[str, Any] = {
            "public_url": None,
            "tailnet_url": None,
            "provider": None,
            "tailscale_serve_enabled": False,
            "tailscale_funnel_enabled": False,
            "updated_at": None,
        }
        self.room_id = "00000000-0000-0000-0000-000000000001"
        self.kadan_participant = {
            "id": "10000000-0000-4000-8000-000000000001",
            "room_id": self.room_id,
            "handle": "kadan",
            "display_name": "Kadan Agent",
            "kind": "kadan_agent",
            "agent_key": "kadan",
            "description": "",
            "enabled": True,
            "revoked_at": None,
            "last_seen_at": None,
            "cursor_seq": 0,
            "pet": None,
            "version": 1,
            "created_at": "2026-11-28T00:00:00Z",
            "updated_at": "2026-11-28T00:00:00Z",
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if path == "/api/owner-auth/status" and method == "GET":
            return httpx.Response(
                200,
                json={
                    "configured": self.owner_configured,
                    "created_at": "2026-11-28T00:00:00Z"
                    if self.owner_configured
                    else None,
                    "updated_at": "2026-11-28T00:00:00Z"
                    if self.owner_configured
                    else None,
                    "password_updated_at": (
                        "2026-11-28T00:00:00Z" if self.owner_configured else None
                    ),
                },
            )
        if path == "/api/owner-auth/sessions/resolve" and method == "POST":
            body = json.loads(request.content)
            if body.get("token_hash") == self.session_hash:
                return httpx.Response(
                    200,
                    json={
                        "id": "20000000-0000-4000-8000-000000000001",
                        "label": "Remote browser",
                        "client_ip": "100.64.0.9",
                        "created_at": "2026-11-28T00:00:00Z",
                        "last_used_at": "2026-11-28T00:00:00Z",
                        "expires_at": "2026-12-28T00:00:00Z",
                        "revoked_at": None,
                    },
                )
            return httpx.Response(200, json=None)
        if path == "/api/remote-access" and method == "GET":
            return httpx.Response(200, json=self.remote_access)
        if path == "/api/remote-access" and method == "PUT":
            body = json.loads(request.content)
            if body.get("clear_public_url"):
                self.remote_access["public_url"] = None
            elif body.get("public_url") is not None:
                self.remote_access["public_url"] = body["public_url"]
            if body.get("clear_tailnet_url"):
                self.remote_access["tailnet_url"] = None
            elif body.get("tailnet_url") is not None:
                self.remote_access["tailnet_url"] = body["tailnet_url"]
            if body.get("clear_provider"):
                self.remote_access["provider"] = None
            elif body.get("provider") is not None:
                self.remote_access["provider"] = body["provider"]
            if body.get("tailscale_serve_enabled") is not None:
                self.remote_access["tailscale_serve_enabled"] = body[
                    "tailscale_serve_enabled"
                ]
            if body.get("tailscale_funnel_enabled") is not None:
                self.remote_access["tailscale_funnel_enabled"] = body[
                    "tailscale_funnel_enabled"
                ]
            self.remote_access["updated_at"] = "2026-11-28T01:00:00Z"
            return httpx.Response(200, json=self.remote_access)
        if path == "/api/agents" and method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "key": "kadan",
                        "name": "Kadan Agent",
                        "selected_pet_id": None,
                        "created_at": "2026-11-28T00:00:00Z",
                        "updated_at": "2026-11-28T00:00:00Z",
                    }
                ],
            )
        if (
            path == f"/api/group-chat/rooms/{self.room_id}/participants"
            and method == "POST"
        ):
            return httpx.Response(201, json=self.kadan_participant)
        if path == "/api/group-chat/rooms/default" and method == "GET":
            return httpx.Response(
                200,
                json={
                    "id": self.room_id,
                    "title": "Group Chat",
                    "kind": "group",
                    "direct_participant_id": None,
                    "consecutive_agent_turns": 0,
                    "max_consecutive_agent_turns": 6,
                    "version": 1,
                    "created_at": "2026-11-28T00:00:00Z",
                    "updated_at": "2026-11-28T00:00:00Z",
                },
            )
        if (
            path == f"/api/group-chat/rooms/{self.room_id}/participants"
            and method == "GET"
        ):
            return httpx.Response(200, json=[self.kadan_participant])
        if path == f"/api/group-chat/rooms/{self.room_id}/messages" and method == "GET":
            return httpx.Response(
                200,
                json={
                    "room": {
                        "id": self.room_id,
                        "title": "Group Chat",
                        "kind": "group",
                        "direct_participant_id": None,
                        "consecutive_agent_turns": 0,
                        "max_consecutive_agent_turns": 6,
                        "version": 1,
                        "created_at": "2026-11-28T00:00:00Z",
                        "updated_at": "2026-11-28T00:00:00Z",
                    },
                    "messages": [],
                    "latest_seq": 0,
                    "has_more": False,
                },
            )
        if (
            path == f"/api/group-chat/rooms/{self.room_id}/subscriptions"
            and method == "GET"
        ):
            return httpx.Response(200, json=[])
        return httpx.Response(404, json={"detail": f"Unhandled {method} {path}"})


def _make_remote_access_client(
    fake_tsuchi: FakeTsuchiForRemoteAccess,
    manager: TailscaleManager,
    *,
    server_port: int | None = 8420,
):
    settings = Settings(
        tsuchi_url="http://tsuchi.local",
        hikari_url="http://hikari.local",
        server_port=server_port,
        local_auth_token="host-secret-token",
    )
    app = create_app(settings)
    transport = httpx.MockTransport(fake_tsuchi.handle)
    http_client = httpx.AsyncClient(transport=transport)

    client = TestClient(app)
    client.__enter__()
    app.state.services = LocalServices(http_client, settings)
    app.state.tailscale_manager = manager
    return client, http_client


def test_remote_access_routes_enforce_password_auto_save_and_group_chat_plugin():
    fake_tsuchi = FakeTsuchiForRemoteAccess(owner_configured=False)
    serve_state = {"serve": "{}", "seen_ports": []}

    async def fake_run(argv, *, timeout, platform_name=None):
        args = argv[1:]
        if args == ["status", "--json"]:
            return CommandResult(0, _status_json(), "")
        if args == ["serve", "status", "--json"]:
            return CommandResult(0, serve_state["serve"], "")
        if args in (
            ["funnel", "--https=443", "off"],
            ["serve", "--https=443", "off"],
            ["serve", "reset"],
        ):
            serve_state["serve"] = "{}"
            return CommandResult(0, "", "")
        return CommandResult(0, "", "")

    async def fake_stream(
        argv, *, timeout, platform_name=None, keep_alive_on_url=False
    ):
        args = argv[1:]
        target = args[-1]
        port = int(target.rsplit(":", 1)[1])
        serve_state["seen_ports"].append(port)
        serve_state["serve"] = _serve_json(
            port=port, allow_funnel=(args[0] == "funnel")
        )
        return CommandResult(0, "ok", ""), None, None

    manager = TailscaleManager(
        platform_name="linux",
        find_binary=lambda: "/usr/bin/tailscale",
        run_command=fake_run,
        run_streaming=fake_stream,
    )
    client, http_client = _make_remote_access_client(
        fake_tsuchi, manager, server_port=8420
    )
    try:
        # 1. Host status works before password is set, reports can_manage=True.
        status_res = client.get("/api/remote-access/status")
        assert status_res.status_code == 200
        data = status_res.json()
        assert data["can_manage"] is True
        assert data["owner_password_configured"] is False
        assert data["tailscale"]["state"] == "connected"
        assert data["tailscale"]["target_port"] == 8420

        # 2. Enabling Funnel or Tailnet WITHOUT owner password is rejected (409).
        blocked = client.post(
            "/api/remote-access/tailscale/sharing", json={"mode": "funnel"}
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "owner_password_required"

        # Turning sharing off is still allowed even without a password.
        off_ok = client.post(
            "/api/remote-access/tailscale/sharing", json={"mode": "off"}
        )
        assert off_ok.status_code == 200
        assert off_ok.json()["ok"] is True

        # 3. Once owner password is set, enabling Funnel targets active port 8420
        #    and auto-saves https://home-pc.tail1234.ts.net in Tsuchi.
        fake_tsuchi.owner_configured = True
        enabled = client.post(
            "/api/remote-access/tailscale/sharing", json={"mode": "funnel"}
        )
        assert enabled.status_code == 200
        body = enabled.json()
        assert body["ok"] is True
        assert serve_state["seen_ports"] == [8420]
        assert (
            body["status"]["saved"]["public_url"] == "https://home-pc.tail1234.ts.net"
        )
        assert (
            body["status"]["saved"]["tailnet_url"] == "https://home-pc.tail1234.ts.net"
        )
        assert body["status"]["saved"]["tailscale_funnel_enabled"] is True

        # 4. Group Chat snapshot and plugin .zip automatically use the saved Funnel URL!
        gc_res = client.get("/api/group-chat")
        assert gc_res.status_code == 200, gc_res.text
        gc_snap = gc_res.json()
        assert gc_snap["public_url"] == "https://home-pc.tail1234.ts.net"
        assert gc_snap["plugin_readiness"]["ready"] is True
        assert (
            gc_snap["plugin_readiness"]["public_url"]
            == "https://home-pc.tail1234.ts.net"
        )
        assert (
            gc_snap["plugin_readiness"]["mcp_url"]
            == "https://home-pc.tail1234.ts.net/mcp/group-chat"
        )

        zip_resp = client.get("/api/group-chat/chatgpt-plugin.zip")
        assert zip_resp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            mcp_cfg = json.loads(zf.read("mcp.json"))
            server = mcp_cfg["mcpServers"]["kadan-group-chat"]
            assert server["url"] == "https://home-pc.tail1234.ts.net/mcp/group-chat"

        # Query parameters cannot override the active Tailscale Funnel URL.
        ignored_override = client.get(
            "/api/group-chat/chatgpt-plugin.zip",
            params={"public_url": "https://custom.example.com"},
        )
        assert ignored_override.status_code == 200
        with zipfile.ZipFile(io.BytesIO(ignored_override.content)) as zf:
            mcp_cfg = json.loads(zf.read("mcp.json"))
            assert (
                mcp_cfg["mcpServers"]["kadan-group-chat"]["url"]
                == "https://home-pc.tail1234.ts.net/mcp/group-chat"
            )

        # 5. Remote authenticated session gets read-only status (can_manage=False)
        #    and cannot change host Tailscale settings (403 local_only).
        remote_headers = {
            "Host": "home-pc.tail1234.ts.net",
            "X-Forwarded-Proto": "https",
            "Authorization": f"Bearer {fake_tsuchi.session_token}",
        }
        remote_status = client.get("/api/remote-access/status", headers=remote_headers)
        assert remote_status.status_code == 200
        assert remote_status.json()["can_manage"] is False
        assert (
            remote_status.json()["saved"]["public_url"]
            == "https://home-pc.tail1234.ts.net"
        )

        remote_mutate = client.post(
            "/api/remote-access/tailscale/sharing",
            headers=remote_headers,
            json={"mode": "off"},
        )
        assert remote_mutate.status_code == 403
        assert remote_mutate.json()["code"] == "local_only"

        remote_login = client.post(
            "/api/remote-access/tailscale/login",
            headers=remote_headers,
        )
        assert remote_login.status_code == 403
        assert remote_login.json()["code"] == "local_only"

        # Unauthenticated remote request gets 401.
        unauth = client.get(
            "/api/remote-access/status",
            headers={"Host": "home-pc.tail1234.ts.net", "X-Forwarded-Proto": "https"},
        )
        assert unauth.status_code == 401

        # 6. Turning Funnel off clears Tailscale-managed saved URLs and blocks plugin download.
        turned_off = client.post(
            "/api/remote-access/tailscale/sharing", json={"mode": "off"}
        )
        assert turned_off.status_code == 200
        assert turned_off.json()["status"]["saved"]["public_url"] is None
        assert turned_off.json()["status"]["saved"]["tailnet_url"] is None
        assert turned_off.json()["status"]["saved"]["tailscale_funnel_enabled"] is False

        blocked_zip = client.get("/api/group-chat/chatgpt-plugin.zip")
        assert blocked_zip.status_code == 409
        blocked_body = blocked_zip.json()
        assert blocked_body["code"] == "tailscale_funnel_disabled"
        assert blocked_body["readiness"]["ready"] is False
        assert blocked_body["readiness"]["tailscale_funnel_enabled"] is False

        gc_after = client.get("/api/group-chat")
        assert gc_after.status_code == 200
        assert gc_after.json()["plugin_readiness"]["ready"] is False
        assert (
            gc_after.json()["plugin_readiness"]["blocking_reason"]
            == "tailscale_funnel_disabled"
        )
    finally:
        client.__exit__(None, None, None)
        asyncio.run(http_client.aclose())
