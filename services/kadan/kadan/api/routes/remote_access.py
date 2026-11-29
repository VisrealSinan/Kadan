"""Guided Tailscale & Tailscale Funnel remote-access routes."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..config import ServiceError
from ..owner_auth import require_owner_auth, validate_csrf_for_cookie_request
from ..tailscale import (
    TailscaleActivationKind,
    TailscaleManager,
    TailscaleSharingMode,
    TailscaleStatus,
)

router = APIRouter(prefix="/api/remote-access", tags=["RemoteAccess"])


class SavedRemoteAccessInfo(BaseModel):
    public_url: str | None = None
    tailnet_url: str | None = None
    provider: Literal["tailscale", "manual"] | None = None
    tailscale_serve_enabled: bool = False
    tailscale_funnel_enabled: bool = False
    updated_at: str | None = None


class RemoteAccessStatusResponse(BaseModel):
    can_manage: bool
    owner_password_configured: bool
    tailscale: TailscaleStatus
    saved: SavedRemoteAccessInfo


class TailscaleSharingRequest(BaseModel):
    mode: TailscaleSharingMode


class RemoteAccessActionResponse(BaseModel):
    ok: bool
    message: str
    error_code: str | None = None
    auth_url: str | None = None
    activation_url: str | None = None
    activation_kind: TailscaleActivationKind | None = None
    status: RemoteAccessStatusResponse


def resolve_active_server_port(request: Request) -> int:
    """Resolve Kadan's active Combined API port for Tailscale Serve/Funnel targets."""
    settings = request.app.state.services.settings
    if settings.server_port is not None:
        return settings.server_port

    server = request.scope.get("server")
    if (
        isinstance(server, (tuple, list))
        and len(server) >= 2
        and isinstance(server[1], int)
        and 1 <= server[1] <= 65535
        and str(server[0]) != "testserver"
    ):
        return server[1]

    for raw_url in (settings.tsuchi_url, settings.hikari_url):
        parsed = urlsplit(raw_url)
        if parsed.path.rstrip("/") in {"/tsuchi", "/hikari"} and parsed.port:
            return parsed.port

    parsed_hikari = urlsplit(settings.hikari_url)
    if parsed_hikari.port:
        return parsed_hikari.port
    return 8000


def _tailscale_manager(request: Request) -> TailscaleManager:
    manager = getattr(request.app.state, "tailscale_manager", None)
    if manager is None:
        manager = TailscaleManager()
        request.app.state.tailscale_manager = manager
    return manager


def _parse_saved(raw: dict | None) -> SavedRemoteAccessInfo:
    if not isinstance(raw, dict):
        return SavedRemoteAccessInfo()
    return SavedRemoteAccessInfo.model_validate(raw)


async def _sync_saved_remote_access(
    services,
    ts: TailscaleStatus,
    *,
    explicit_turn_off: bool = False,
) -> SavedRemoteAccessInfo:
    """Persist detected Tailscale HTTPS / Funnel URLs into Tsuchi when live state changes."""
    try:
        saved = _parse_saved(await services.remote_access.get_settings())
    except ServiceError:
        return SavedRemoteAccessInfo()

    if explicit_turn_off:
        should_clear_tailscale = saved.provider == "tailscale" or (
            saved.tailscale_serve_enabled or saved.tailscale_funnel_enabled
        )
        if not should_clear_tailscale:
            return saved
        try:
            updated = await services.remote_access.update_settings(
                clear_public_url=(saved.provider != "manual"),
                clear_tailnet_url=True,
                clear_provider=(saved.provider == "tailscale"),
                tailscale_serve_enabled=False,
                tailscale_funnel_enabled=False,
            )
            return _parse_saved(updated)
        except ServiceError:
            return saved

    if ts.state != "connected":
        return saved

    if ts.funnel_enabled and ts.https_url:
        if (
            saved.public_url == ts.https_url
            and saved.tailnet_url == ts.https_url
            and saved.provider == "tailscale"
            and saved.tailscale_serve_enabled
            and saved.tailscale_funnel_enabled
        ):
            return saved
        try:
            updated = await services.remote_access.update_settings(
                public_url=ts.https_url,
                tailnet_url=ts.https_url,
                provider="tailscale",
                tailscale_serve_enabled=True,
                tailscale_funnel_enabled=True,
            )
            return _parse_saved(updated)
        except ServiceError:
            return saved

    if ts.serve_enabled and ts.https_url:
        clear_public = saved.provider == "tailscale" and saved.public_url is not None
        next_provider = "tailscale" if saved.provider != "manual" else None
        if (
            not clear_public
            and saved.tailnet_url == ts.https_url
            and saved.tailscale_serve_enabled
            and not saved.tailscale_funnel_enabled
            and (next_provider is None or saved.provider == next_provider)
        ):
            return saved
        try:
            updated = await services.remote_access.update_settings(
                clear_public_url=clear_public,
                tailnet_url=ts.https_url,
                provider=next_provider,
                tailscale_serve_enabled=True,
                tailscale_funnel_enabled=False,
            )
            return _parse_saved(updated)
        except ServiceError:
            return saved

    # Tailscale is connected and neither Serve nor Funnel is routing Kadan.
    if saved.provider == "tailscale" and (
        saved.public_url is not None
        or saved.tailnet_url is not None
        or saved.tailscale_serve_enabled
        or saved.tailscale_funnel_enabled
    ):
        try:
            updated = await services.remote_access.update_settings(
                clear_public_url=True,
                clear_tailnet_url=True,
                clear_provider=True,
                tailscale_serve_enabled=False,
                tailscale_funnel_enabled=False,
            )
            return _parse_saved(updated)
        except ServiceError:
            return saved

    return saved


async def _build_status_response(
    request: Request,
    *,
    can_manage: bool,
    owner_password_configured: bool,
    ts: TailscaleStatus,
    explicit_turn_off: bool = False,
) -> RemoteAccessStatusResponse:
    saved = await _sync_saved_remote_access(
        request.app.state.services,
        ts,
        explicit_turn_off=explicit_turn_off,
    )
    return RemoteAccessStatusResponse(
        can_manage=can_manage,
        owner_password_configured=owner_password_configured,
        tailscale=ts,
        saved=saved,
    )


async def _require_local_host_management(request: Request):
    auth = await require_owner_auth(request)
    if not auth.is_local:
        raise ServiceError(
            "Tailscale settings can only be changed on the computer hosting Kadan.",
            403,
            "local_only",
        )
    if auth.auth_method != "local_token":
        validate_csrf_for_cookie_request(request)
    return auth


@router.get("/status", response_model=RemoteAccessStatusResponse)
async def get_remote_access_status(request: Request) -> RemoteAccessStatusResponse:
    auth = await require_owner_auth(request)
    port = resolve_active_server_port(request)
    ts = await _tailscale_manager(request).status(target_port=port)
    return await _build_status_response(
        request,
        can_manage=auth.is_local,
        owner_password_configured=auth.configured,
        ts=ts,
    )


@router.post("/tailscale/login", response_model=RemoteAccessActionResponse)
async def start_tailscale_login(request: Request) -> RemoteAccessActionResponse:
    auth = await _require_local_host_management(request)
    port = resolve_active_server_port(request)
    action = await _tailscale_manager(request).start_login(target_port=port)
    status = await _build_status_response(
        request,
        can_manage=auth.is_local,
        owner_password_configured=auth.configured,
        ts=action.status,
    )
    return RemoteAccessActionResponse(
        ok=action.ok,
        message=action.message,
        error_code=action.error_code,
        auth_url=action.auth_url,
        activation_url=action.activation_url,
        activation_kind=action.activation_kind,
        status=status,
    )


@router.post("/tailscale/sharing", response_model=RemoteAccessActionResponse)
async def set_tailscale_sharing(
    request: Request, body: TailscaleSharingRequest
) -> RemoteAccessActionResponse:
    auth = await _require_local_host_management(request)
    if body.mode != "off" and not auth.configured:
        raise ServiceError(
            "Create a Kadan password first before turning on remote access.",
            409,
            "owner_password_required",
        )
    port = resolve_active_server_port(request)
    action = await _tailscale_manager(request).set_sharing(
        mode=body.mode, target_port=port
    )
    status = await _build_status_response(
        request,
        can_manage=auth.is_local,
        owner_password_configured=auth.configured,
        ts=action.status,
        explicit_turn_off=(body.mode == "off" and action.ok),
    )
    return RemoteAccessActionResponse(
        ok=action.ok,
        message=action.message,
        error_code=action.error_code,
        auth_url=action.auth_url,
        activation_url=action.activation_url,
        activation_kind=action.activation_kind,
        status=status,
    )
