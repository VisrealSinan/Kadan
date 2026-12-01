# Guided Tailscale and Funnel setup

See [Security and remote access](../../user-expectations/security.md) for the user-facing expectations and [Owner authentication for remote access](owner-auth.md) for how `OwnerAuthMiddleware` isolates public Funnel traffic from private Tailnet access.

The UI drives these endpoints from the guided setup in **Settings → Access from other devices**, which shows one step at a time and polls status while Tailscale is being installed or signed in to. The sharing modes `tailnet` and `funnel` appear as **My devices only** and **My devices and apps I connect**; `off` is **Stop sharing**.

## Service boundaries and ownership

- **Kadan API (`services/kadan/kadan/api/tailscale.py`, `routes/remote_access.py`)** runs on the host computer inside the Combined API and drives the local `tailscale` CLI safely without shell interpolation.
- **Tsuchi (`services/tsuchi/tsuchi/repository.py`)** persists the singleton `remote_access_settings` table (`GET`/`PUT /api/remote-access`) storing the active `public_url`, `tailnet_url`, `provider`, and last synced Tailscale Serve/Funnel flags so Group Chat plugin downloads and future integrations read the live HTTPS address without re-querying or manual typing.
- **Desktop supervisor (`apps/kadan/src-tauri/src/supervisor.rs`)** passes `KADAN_SERVER_PORT` to the Combined API so Tailscale Serve and Funnel always target Kadan's actual active listening port (`resolve_active_server_port` falls back to ASGI `scope["server"]`, combined `/tsuchi` or `/hikari` URL port, and `8000`).

## Cross-platform CLI discovery and execution

`TailscaleManager` in `services/kadan/kadan/api/tailscale.py` supports Linux and Windows with full parity:

- **Binary lookup (`find_tailscale_binary`):** checks `KADAN_TAILSCALE_BIN` (if set), `PATH` (`tailscale.exe` / `tailscale` on Windows; `tailscale` on POSIX), and standard install locations (`%ProgramFiles%\Tailscale\tailscale.exe`, `%ProgramFiles(x86)%\Tailscale\tailscale.exe`, `%LocalAppData%\Tailscale\tailscale.exe`, legacy `Tailscale IPN` paths on Windows; `/usr/bin/tailscale`, `/usr/local/bin/tailscale`, `/snap/bin/tailscale`, `/sbin/tailscale`, `/usr/sbin/tailscale` on Linux).
- **Safe execution:** invokes `asyncio.create_subprocess_exec` with argument arrays, `stdin=DEVNULL`, bounded output buffers (`256 KiB`), and bounded timeouts (`10s` for status queries, `20s` for sharing changes). On Windows, passes `CREATE_NO_WINDOW` (`0x08000000`) to prevent console window flashes.
- **Status inspection:** parses `tailscale status --json` (`BackendState`, `Self.DNSName`, `Self.Online`, `Self.Capabilities`/`CapMap`, `CertDomains`, `CurrentTailnet`, `User`, `AuthURL`) and `tailscale serve status --json` (`Web` port `443` root `/` proxy target and `AllowFunnel`) to determine whether Kadan's active local port is served privately (`tailnet`), publicly (`funnel`), off (`off`), or conflicting with another local service on port `443`.
- **Interactive login and activation URLs:** `tailscale up --timeout=5m` and `tailscale serve`/`funnel --bg --https=443 --yes http://127.0.0.1:<port>` stream stdout/stderr line-by-line so `https://login.tailscale.com/...` URLs are captured immediately without blocking HTTP requests. Login processes stay tracked in the background (up to 5 minutes, cleaned up on completion or app shutdown) while the UI polls status; Serve/Funnel activation prompts (such as Funnel or HTTPS needing one-time enablement in the Tailscale admin dashboard) terminate the waiting CLI call after extracting the activation URL and return a structured `activation_url` + `activation_kind`. Older Tailscale CLIs that reject `--yes` automatically retry without it.

## Security and access rules

- All `/kadan/api/remote-access/*` endpoints are blocked (`404`) on public Tailscale Funnel traffic (`Tailscale-Funnel-Request`) by `OwnerAuthMiddleware`.
- `GET /api/remote-access/status` requires `require_owner_auth(request)` and sets `can_manage = auth.is_local`. Authenticated remote browsers and Desktop Connect sessions see read-only status and the active HTTPS address.
- `POST /api/remote-access/tailscale/login` and `POST /api/remote-access/tailscale/sharing` require `auth.is_local` (`403 local_only` remotely) and CSRF validation for non-`local_token` requests.
- Enabling `tailnet` or `funnel` mode requires an owner password to be configured (`409 owner_password_required`); turning sharing `off` stays permitted even if the password was removed.
- When `funnel` is active, Tailscale forwards both private Tailnet traffic (without `Tailscale-Funnel-Request`) and public internet traffic (with `Tailscale-Funnel-Request: ?1`) to the Combined API; `OwnerAuthMiddleware` keeps public traffic strictly on Group Chat MCP/OAuth endpoints while requiring owner sign-in for private Tailnet access to the full Kadan UI/API.

## Auto-sync and Group Chat integration

- Whenever live Tailscale status reports `connected` with Kadan served over `funnel` or `tailnet` (or turned off), `routes/remote_access.py` syncs `public_url`, `tailnet_url`, `provider`, and flags to Tsuchi's `/api/remote-access`. Transient offline states do not overwrite manual URLs.
- `GET /api/group-chat` includes `public_url` and `plugin_readiness` (using `TailscaleManager.cached_status` with a 5s TTL invalidated on mutations), while `GET /api/group-chat/chatgpt-plugin/readiness` and `GET /api/group-chat/chatgpt-plugin.zip` perform a live check requiring owner password + connected Tailscale + active Tailscale Funnel before populating the plugin strictly from Tailscale's active `https://<machine>.<tailnet>.ts.net` address (rejecting unready downloads with `409` and never falling back to local or manual URLs).
