"""Unit tests for Tsuchi durable remote-access settings storage."""

from fastapi.testclient import TestClient
from tsuchi.config import Settings
from tsuchi.main import create_app
from tsuchi.models import RemoteAccessSettingsUpdate
from tsuchi.repository import Repository


def test_remote_access_settings_roundtrip_and_clear(tmp_path):
    repo = Repository(tmp_path)
    repo.initialize()

    initial = repo.get_remote_access_settings()
    assert initial.public_url is None
    assert initial.tailnet_url is None
    assert initial.provider is None
    assert initial.tailscale_serve_enabled is False
    assert initial.tailscale_funnel_enabled is False
    assert initial.updated_at is None

    saved = repo.update_remote_access_settings(
        RemoteAccessSettingsUpdate(
            public_url="https://My-PC.Tail1234.ts.net./",
            tailnet_url="https://My-PC.Tail1234.ts.net:443/",
            provider="tailscale",
            tailscale_serve_enabled=True,
            tailscale_funnel_enabled=True,
        )
    )
    assert saved.public_url == "https://my-pc.tail1234.ts.net"
    assert saved.tailnet_url == "https://my-pc.tail1234.ts.net"
    assert saved.provider == "tailscale"
    assert saved.tailscale_serve_enabled is True
    assert saved.tailscale_funnel_enabled is True
    assert saved.updated_at is not None

    # Persists across Repository reload.
    reloaded = Repository(tmp_path).get_remote_access_settings()
    assert reloaded.public_url == "https://my-pc.tail1234.ts.net"
    assert reloaded.tailscale_funnel_enabled is True

    # Switching from Funnel to Tailnet-only clears public_url while keeping tailnet_url.
    private_only = repo.update_remote_access_settings(
        RemoteAccessSettingsUpdate(
            clear_public_url=True,
            tailscale_funnel_enabled=False,
        )
    )
    assert private_only.public_url is None
    assert private_only.tailnet_url == "https://my-pc.tail1234.ts.net"
    assert private_only.tailscale_serve_enabled is True
    assert private_only.tailscale_funnel_enabled is False
    assert private_only.provider == "tailscale"

    # Clearing everything returns to an empty saved state.
    cleared = repo.update_remote_access_settings(
        RemoteAccessSettingsUpdate(
            clear_public_url=True,
            clear_tailnet_url=True,
            clear_provider=True,
            tailscale_serve_enabled=False,
            tailscale_funnel_enabled=False,
        )
    )
    assert cleared.public_url is None
    assert cleared.tailnet_url is None
    assert cleared.provider is None
    assert cleared.tailscale_serve_enabled is False
    assert cleared.tailscale_funnel_enabled is False


def test_remote_access_http_routes_and_validation(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app) as client:
        res = client.get("/api/remote-access")
        assert res.status_code == 200
        assert res.json()["public_url"] is None

        updated = client.put(
            "/api/remote-access",
            json={
                "public_url": "https://kadan-box.tail9999.ts.net",
                "tailnet_url": "https://kadan-box.tail9999.ts.net",
                "provider": "tailscale",
                "tailscale_serve_enabled": True,
                "tailscale_funnel_enabled": True,
            },
        )
        assert updated.status_code == 200
        body = updated.json()
        assert body["public_url"] == "https://kadan-box.tail9999.ts.net"
        assert body["tailscale_funnel_enabled"] is True

        # Reject non-HTTPS, embedded credentials, query strings, and conflicting clear flags.
        for bad_payload in (
            {"public_url": "http://kadan-box.tail9999.ts.net"},
            {"public_url": "https://user:pass@kadan-box.tail9999.ts.net"},
            {"public_url": "https://kadan-box.tail9999.ts.net?foo=bar"},
            {"public_url": "https://kadan-box.tail9999.ts.net#frag"},
            {
                "public_url": "https://kadan-box.tail9999.ts.net",
                "clear_public_url": True,
            },
        ):
            bad = client.put("/api/remote-access", json=bad_payload)
            assert bad.status_code == 422, bad_payload
