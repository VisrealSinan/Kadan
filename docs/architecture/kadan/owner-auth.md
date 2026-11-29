# Owner authentication for remote access

See [Security and remote access](../../user-expectations/security.md) for the user-facing expectations.

## Trust boundary (local vs remote)

The Combined API (`services/api/combined/owner_auth.py`) wraps all mounted services (`/kadan`, `/tsuchi`, `/hikari`) in `OwnerAuthMiddleware` for both HTTP and WebSocket connections:

1. **Trusted local requests** pass without an owner session:
   - Requests carrying a valid `X-Kadan-Local-Token` matching `KADAN_LOCAL_AUTH_TOKEN` (generated per launch by `apps/kadan/src-tauri/src/supervisor.rs` and shared with the Combined API, `kadan.runner`, local `WorkSidecar`, and `proxy.rs` in `Host` mode only).
   - Direct loopback requests (`127.0.0.1` / `::1`) with a loopback `Host` header (`localhost`, `127.0.0.1`, `::1`) and **no** reverse-proxy forwarding headers (`X-Forwarded-For`, `X-Forwarded-Host`, `X-Forwarded-Proto`, `Forwarded`, `X-Real-IP`, `CF-Connecting-IP`, `Tailscale-User-*`).
   - Any request arriving through a local reverse proxy or Tailscale Funnel carries forwarding headers and/or a non-loopback `Host` header, so it is always classified as **remote**.
2. **Remote requests** must present a valid opaque owner session token (`kdn_own_...`) via either the `kadan_session` cookie or `Authorization: Bearer kdn_own_...`.
   - When no owner password is configured yet, remote requests receive HTTP `401` (`code: "auth_not_configured"`) or WebSocket close `4401`.
   - When configured without a valid session, remote requests receive HTTP `401` (`code: "auth_required"`) or WebSocket close `4401`.
3. **Exempt machine/discovery/public paths:**
   - Health probes: `/kadan/api/health`, `/tsuchi/api/health`, `/hikari/health`.
   - Owner auth entrypoints: `/kadan/api/auth/status`, `/kadan/api/auth/login`, `/kadan/api/auth/login-form`, `/kadan/api/auth/logout`.
   - External MCP & OAuth endpoints (authenticated by their own OAuth/Bearer tokens): `/.well-known/oauth-*`, `/.well-known/openid-configuration`, `/kadan/.well-known/*`, `/kadan/api/group-chat/oauth/register`, `/kadan/api/group-chat/oauth/token`, `/kadan/mcp/group-chat`.
   - Hikari worker WebSocket: `/hikari/v1/workers` (authenticated by `HIKARI_WORKER_TOKEN` inside Hikari).
   - Static frontend shell (`/`, `/server`, `/assets/*`) so the sign-in screen can render; all user data lives behind protected API routes.
4. **Group Chat OAuth consent (`/kadan/api/group-chat/oauth/authorize`):**
   - `GET` and `POST` delegate enforcement to Kadan's route handler (`services/kadan/kadan/api/routes/group_chat_oauth.py`), which checks `resolve_owner_auth(request)` and `validate_csrf_for_cookie_request(request)` before reading room data or issuing authorization codes.
   - Unauthenticated remote browsers receive an HTML owner sign-in form (`POST /kadan/api/auth/login-form`) that sets the `kadan_session` cookie and redirects back to the exact authorize URL.
   - `require_owner_auth(request)` in `services/kadan/kadan/api/owner_auth.py` provides the reusable guard for Kadan routes and future OAuth/MCP isolation work.

## Persistence & cryptography

Owner credentials and sessions live in Tsuchi SQLite (`services/tsuchi/tsuchi/repository.py`):

- **`owner_auth` table (singleton `id = 1`):** stores `password_hash` formatted as `scrypt$16384$8$1$<salt_b64>$<dk_b64>` via stdlib `hashlib.scrypt` (`services/tsuchi/tsuchi/owner_passwords.py`), verified with `hmac.compare_digest`. Password hashes are never returned by any API endpoint.
- **`owner_sessions` table:** stores `token_hash` (SHA-256 hex digest of the raw `kdn_own_...` token), client `label`, `client_ip`, `created_at`, `last_used_at`, `expires_at` (sliding 30-day TTL), and `revoked_at`. Raw tokens are never stored; token hashes are never returned by API endpoints.

## Cookies, CSRF, and rate limiting

- `kadan_session` cookies are set with `HttpOnly`, `SameSite=Lax`, `Path=/`, 30-day `Max-Age`, and `Secure` whenever the request arrives over HTTPS (`https` scheme or `X-Forwarded-Proto: https`).
- Cookie-authenticated state-changing HTTP requests (`POST`, `PUT`, `PATCH`, `DELETE`) and cookie-authenticated WebSocket upgrades verify `Sec-Fetch-Site != cross-site` and match `Origin`/`Referer` against the request's scheme and `Host`/`X-Forwarded-Host` (never against the untrusted `Origin` header).
- Failed owner login attempts (and remote password-change current-password failures) are rate-limited in memory per client IP (10 per 15 min) and globally (30 per 15 min) via `OwnerLoginRateLimiter`.

## Desktop app proxy (`apps/kadan/src-tauri/`)

- In `Host` mode, `ServerSupervisor` creates a per-launch random `KADAN_LOCAL_AUTH_TOKEN` passed to the Combined API, `kadan.runner`, and local `WorkSidecar`. `proxy.rs` attaches `X-Kadan-Local-Token` on HTTP, download, and WebSocket requests only in `Host` mode and strips any client-supplied `X-Kadan-Local-Token`.
- In `Connect` mode, `proxy.rs` never attaches `X-Kadan-Local-Token`. Because the Tauri WebView talks to the loopback proxy over `http://127.0.0.1:<port>` while the remote server may be `https://`, `proxy.rs`:
  - Rewrites `Origin` and `Referer` headers matching the loopback proxy's own origin to the upstream origin so CSRF checks pass without weakening third-party protection.
  - Strips the `Secure` attribute from relayed `Set-Cookie` headers over the local loopback hop so WebKitGTK and WebView2 persist `kadan_session` across reloads.
  - Forwards `Cookie` headers on WebSocket upgrades and downloads, and syncs the remote `kadan_session` cookie to `WorkSidecar` so local coding harnesses can talk to the remote Tsuchi/Hikari APIs.
