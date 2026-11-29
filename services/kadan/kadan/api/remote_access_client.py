"""Tsuchi client for durable remote-access settings."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from .services import LocalServices


class RemoteAccessClient:
    def __init__(self, services: LocalServices):
        self.services = services

    async def get_settings(self) -> dict[str, Any]:
        value = await self.services.json_request("Tsuchi", "GET", "/api/remote-access")
        return dict(value) if isinstance(value, dict) else {}

    async def update_settings(
        self,
        *,
        public_url: str | None = None,
        clear_public_url: bool = False,
        tailnet_url: str | None = None,
        clear_tailnet_url: bool = False,
        provider: Literal["tailscale", "manual"] | None = None,
        clear_provider: bool = False,
        tailscale_serve_enabled: bool | None = None,
        tailscale_funnel_enabled: bool | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "public_url": public_url,
            "clear_public_url": clear_public_url,
            "tailnet_url": tailnet_url,
            "clear_tailnet_url": clear_tailnet_url,
            "provider": provider,
            "clear_provider": clear_provider,
            "tailscale_serve_enabled": tailscale_serve_enabled,
            "tailscale_funnel_enabled": tailscale_funnel_enabled,
        }
        value = await self.services.json_request(
            "Tsuchi", "PUT", "/api/remote-access", json=payload
        )
        return dict(value) if isinstance(value, dict) else {}
