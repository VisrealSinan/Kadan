"""OAuth 2.1 discovery, Dynamic Client Registration, consent UI, and token routes for Group Chat MCP."""

from __future__ import annotations

import base64
import binascii
import json
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ..config import ServiceError
from ..group_chat_oauth import (
    OAUTH_SCOPE,
    GroupChatOAuthService,
    append_query_params,
    authorization_server_metadata,
    group_chat_mcp_url,
    group_chat_oauth_issuer,
    is_valid_pkce_s256_challenge,
    protected_resource_metadata,
    render_oauth_consent_html,
    render_oauth_error_html,
    request_mount_prefix,
    validate_oauth_resource,
    validate_oauth_scope,
    validate_oauth_state,
)
from ..owner_auth import (
    HTML_SECURITY_HEADERS,
    PublicEndpointRateLimiter,
    client_ip_from_request,
    html_security_headers,
    read_bounded_body,
    render_owner_not_configured_html,
    render_owner_signin_html,
    resolve_owner_auth,
    validate_csrf_for_cookie_request,
)

router = APIRouter()

MAX_OAUTH_BODY_BYTES = 16 * 1024


def _oauth_service(request: Request) -> GroupChatOAuthService:
    return GroupChatOAuthService(
        request.app.state.services,
        cimd_fetcher=getattr(request.app.state, "group_chat_cimd_fetcher", None),
    )


def _rate_limit_key(request: Request) -> str:
    return client_ip_from_request(request) or "unknown"


def _oauth_register_limiter(request: Request) -> PublicEndpointRateLimiter:
    limiter = getattr(request.app.state, "group_chat_oauth_register_limiter", None)
    if limiter is None:
        limiter = PublicEndpointRateLimiter(
            per_client_limit=10, global_limit=30, window_seconds=60.0
        )
        request.app.state.group_chat_oauth_register_limiter = limiter
    return limiter


def _oauth_token_limiter(request: Request) -> PublicEndpointRateLimiter:
    limiter = getattr(request.app.state, "group_chat_oauth_token_limiter", None)
    if limiter is None:
        limiter = PublicEndpointRateLimiter(
            per_client_limit=30, global_limit=120, window_seconds=60.0
        )
        request.app.state.group_chat_oauth_token_limiter = limiter
    return limiter


def _oauth_authorize_limiter(request: Request) -> PublicEndpointRateLimiter:
    limiter = getattr(request.app.state, "group_chat_oauth_authorize_limiter", None)
    if limiter is None:
        limiter = PublicEndpointRateLimiter(
            per_client_limit=30, global_limit=120, window_seconds=60.0
        )
        request.app.state.group_chat_oauth_authorize_limiter = limiter
    return limiter


def _oauth_json_error(
    error: str,
    description: str,
    status_code: int = 400,
    *,
    retry_after: int | None = None,
) -> JSONResponse:
    headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        {"error": error, "error_description": description},
        status_code=status_code,
        headers=headers,
    )


async def _parse_form_or_json(request: Request) -> dict[str, str]:
    raw_bytes = await read_bounded_body(request, max_bytes=MAX_OAUTH_BODY_BYTES)
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
        if not isinstance(body, dict):
            return {}
        return {str(k): str(v) for k, v in body.items() if v is not None}
    raw = raw_bytes.decode("utf-8", errors="replace")
    parsed = parse_qs(raw, keep_blank_values=True)
    return {k: values[-1] for k, values in parsed.items() if values}


def _extract_basic_client_id(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    scheme, _, encoded = auth.partition(" ")
    if scheme.lower() != "basic" or not encoded.strip():
        return None
    try:
        decoded = base64.b64decode(encoded.strip()).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    client_id, _, _ = decoded.partition(":")
    return client_id or None


# ── RFC 9728 Protected Resource Metadata ─────────────────────────────────────


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/{resource_path:path}")
async def group_chat_protected_resource_metadata(
    request: Request, resource_path: str = ""
) -> JSONResponse:
    _ = resource_path
    return JSONResponse(protected_resource_metadata(request))


# ── RFC 8414 Authorization Server Metadata (+ OIDC discovery fallback) ───────


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/{issuer_path:path}")
@router.get("/.well-known/openid-configuration")
@router.get("/.well-known/openid-configuration/{issuer_path:path}")
@router.get("/api/group-chat/oauth/.well-known/oauth-authorization-server")
@router.get("/api/group-chat/oauth/.well-known/openid-configuration")
async def group_chat_authorization_server_metadata(
    request: Request, issuer_path: str = ""
) -> JSONResponse:
    _ = issuer_path
    return JSONResponse(authorization_server_metadata(request))


# ── RFC 7591 Dynamic Client Registration ─────────────────────────────────────


@router.post("/api/group-chat/oauth/register", status_code=201)
async def register_group_chat_oauth_client(request: Request) -> JSONResponse:
    allowed, retry_after = _oauth_register_limiter(request).allow(
        _rate_limit_key(request)
    )
    if not allowed:
        return _oauth_json_error(
            "temporarily_unavailable",
            "Too many app registration attempts. Wait a moment and try again.",
            429,
            retry_after=retry_after,
        )

    try:
        raw_bytes = await read_bounded_body(request, max_bytes=MAX_OAUTH_BODY_BYTES)
    except ServiceError as error:
        return _oauth_json_error("invalid_client_metadata", str(error), error.status)

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _oauth_json_error(
            "invalid_client_metadata", "Registration body must be valid JSON."
        )
    if not isinstance(payload, dict):
        return _oauth_json_error(
            "invalid_client_metadata", "Registration body must be a JSON object."
        )
    oauth = _oauth_service(request)
    try:
        registered = await oauth.register_client(payload)
    except ServiceError as error:
        if error.status >= 500:
            return _oauth_json_error(
                "server_error",
                "The server is temporarily unavailable. Try again in a moment.",
                503,
            )
        if error.status == 429:
            return _oauth_json_error(
                "temporarily_unavailable",
                "Too many apps are currently registered. Try again later.",
                429,
            )
        return _oauth_json_error(
            error.code or "invalid_client_metadata", str(error), error.status
        )
    return JSONResponse(
        registered,
        status_code=201,
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


# ── OAuth 2.1 Authorization Endpoint (Browser Consent UI) ────────────────────


def _authorize_next_path(request: Request, query: str | None = None) -> str:
    prefix = request_mount_prefix(request)
    path = request.url.path or "/api/group-chat/oauth/authorize"
    if prefix and not (path == prefix or path.startswith(f"{prefix}/")):
        full_path = f"{prefix}{path}"
    else:
        full_path = path
    raw_query = request.url.query if query is None else query
    return f"{full_path}?{raw_query}" if raw_query else full_path


async def _ensure_owner_for_oauth_consent(
    request: Request, *, fallback_query: str | None = None
) -> HTMLResponse | None:
    """Require owner authentication (and fail-closed CSRF check on cookie POSTs) before consent."""
    auth = await resolve_owner_auth(request)
    if not auth.authenticated:
        if not auth.configured:
            return HTMLResponse(
                render_owner_not_configured_html(),
                status_code=403,
                headers=HTML_SECURITY_HEADERS,
            )
        action_url = f"{request_mount_prefix(request)}/api/auth/login-form"
        return HTMLResponse(
            render_owner_signin_html(
                action_url=action_url,
                next_path=_authorize_next_path(request, query=fallback_query),
                title="Sign in to connect an app",
                subtitle="Enter your Kadan owner password before approving this connection.",
            ),
            status_code=401,
            headers=HTML_SECURITY_HEADERS,
        )
    if auth.auth_method == "cookie":
        try:
            validate_csrf_for_cookie_request(
                request, require_origin_or_fetch_metadata=True
            )
        except ServiceError as error:
            return HTMLResponse(
                render_oauth_error_html("Security check failed", str(error)),
                status_code=403,
                headers=HTML_SECURITY_HEADERS,
            )
    return None


@router.get("/api/group-chat/oauth/authorize", response_class=HTMLResponse)
async def get_group_chat_oauth_authorize(request: Request) -> HTMLResponse:
    allowed, retry_after = _oauth_authorize_limiter(request).allow(
        _rate_limit_key(request)
    )
    if not allowed:
        return HTMLResponse(
            render_oauth_error_html(
                "Too many requests",
                "Too many connection requests right now. Wait a moment and try again.",
            ),
            status_code=429,
            headers={**HTML_SECURITY_HEADERS, "Retry-After": str(retry_after)},
        )

    auth_gate = await _ensure_owner_for_oauth_consent(request)
    if auth_gate is not None:
        return auth_gate

    params = request.query_params
    response_type = params.get("response_type", "")
    client_id = params.get("client_id", "")
    redirect_uri = params.get("redirect_uri", "")
    code_challenge = params.get("code_challenge", "")
    code_challenge_method = params.get("code_challenge_method", "")
    raw_state = params.get("state", "")
    raw_scope = params.get("scope", "") or OAUTH_SCOPE
    raw_resource = params.get("resource", "")

    oauth = _oauth_service(request)
    try:
        client_name, validated_redirect = await oauth.resolve_client(
            client_id, redirect_uri
        )
        scope = validate_oauth_scope(raw_scope)
        state = validate_oauth_state(raw_state)
        resource = (
            validate_oauth_resource(raw_resource, group_chat_mcp_url(request)) or ""
        )
    except ServiceError as error:
        if error.status >= 500:
            return HTMLResponse(
                render_oauth_error_html(
                    "Temporarily unavailable",
                    "Kadan is temporarily unavailable. Try again in a moment.",
                ),
                status_code=503,
                headers=HTML_SECURITY_HEADERS,
            )
        return HTMLResponse(
            render_oauth_error_html("Cannot connect app", str(error)),
            status_code=400,
            headers=HTML_SECURITY_HEADERS,
        )

    if response_type != "code":
        return HTMLResponse(
            render_oauth_error_html(
                "Unsupported sign-in request",
                "Only authorization code sign-in is supported.",
            ),
            status_code=400,
            headers=HTML_SECURITY_HEADERS,
        )
    if code_challenge_method != "S256" or not is_valid_pkce_s256_challenge(
        code_challenge
    ):
        return HTMLResponse(
            render_oauth_error_html(
                "Missing security check",
                "This app must provide a valid PKCE S256 challenge to connect.",
            ),
            status_code=400,
            headers=HTML_SECURITY_HEADERS,
        )

    services = request.app.state.services
    try:
        room = await services.group_chat.default_room()
        await services.group_chat.ensure_kadan_participant(room.id)
        participants = await services.group_chat.list_participants(room.id)
    except ServiceError:
        return HTMLResponse(
            render_oauth_error_html(
                "Temporarily unavailable",
                "Kadan is temporarily unavailable. Try again in a moment.",
            ),
            status_code=503,
            headers=HTML_SECURITY_HEADERS,
        )

    external = [p for p in participants if p.kind == "external_agent"]
    action_url = f"{group_chat_oauth_issuer(request)}/authorize"
    redirect_host = urlsplit(validated_redirect).hostname

    return HTMLResponse(
        render_oauth_consent_html(
            action_url=action_url,
            client_name=client_name,
            room_title=room.title,
            external_participants=external,
            hidden_fields={
                "client_id": client_id.strip(),
                "redirect_uri": validated_redirect,
                "code_challenge": code_challenge.strip(),
                "code_challenge_method": "S256",
                "state": state,
                "scope": scope,
                "resource": resource,
            },
            redirect_host=redirect_host,
        ),
        headers=html_security_headers(form_action_origins=[validated_redirect]),
    )


@router.post("/api/group-chat/oauth/authorize")
async def post_group_chat_oauth_authorize(request: Request):
    allowed, retry_after = _oauth_authorize_limiter(request).allow(
        _rate_limit_key(request)
    )
    if not allowed:
        return HTMLResponse(
            render_oauth_error_html(
                "Too many requests",
                "Too many connection requests right now. Wait a moment and try again.",
            ),
            status_code=429,
            headers={**HTML_SECURITY_HEADERS, "Retry-After": str(retry_after)},
        )

    try:
        form = await _parse_form_or_json(request)
    except ServiceError as error:
        return HTMLResponse(
            render_oauth_error_html("Cannot connect app", str(error)),
            status_code=error.status,
            headers=HTML_SECURITY_HEADERS,
        )

    retry_query = urlencode(
        {
            k: v
            for k, v in {
                "response_type": "code",
                "client_id": form.get("client_id", ""),
                "redirect_uri": form.get("redirect_uri", ""),
                "code_challenge": form.get("code_challenge", ""),
                "code_challenge_method": form.get("code_challenge_method", ""),
                "state": form.get("state", ""),
                "scope": form.get("scope", "") or OAUTH_SCOPE,
                "resource": form.get("resource", ""),
            }.items()
            if v
        }
    )
    auth_gate = await _ensure_owner_for_oauth_consent(
        request, fallback_query=retry_query
    )
    if auth_gate is not None:
        return auth_gate

    response_type = form.get("response_type", "code") or "code"
    client_id = form.get("client_id", "")
    redirect_uri = form.get("redirect_uri", "")
    code_challenge = form.get("code_challenge", "")
    code_challenge_method = form.get("code_challenge_method", "")
    raw_state = form.get("state", "")
    raw_scope = form.get("scope", "") or OAUTH_SCOPE
    raw_resource = form.get("resource", "") or None
    decision = form.get("decision", "deny")

    oauth = _oauth_service(request)
    try:
        client_name, validated_redirect = await oauth.resolve_client(
            client_id, redirect_uri
        )
        scope = validate_oauth_scope(raw_scope)
        state = validate_oauth_state(raw_state)
        resource = validate_oauth_resource(raw_resource, group_chat_mcp_url(request))
    except ServiceError as error:
        if error.status >= 500:
            return HTMLResponse(
                render_oauth_error_html(
                    "Temporarily unavailable",
                    "Kadan is temporarily unavailable. Try again in a moment.",
                ),
                status_code=503,
                headers=HTML_SECURITY_HEADERS,
            )
        return HTMLResponse(
            render_oauth_error_html("Cannot connect app", str(error)),
            status_code=400,
            headers=HTML_SECURITY_HEADERS,
        )

    if response_type != "code":
        return HTMLResponse(
            render_oauth_error_html(
                "Unsupported sign-in request",
                "Only authorization code sign-in is supported.",
            ),
            status_code=400,
            headers=HTML_SECURITY_HEADERS,
        )

    if decision != "approve":
        err_params = {
            "error": "access_denied",
            "error_description": "The user cancelled connecting this agent.",
            "iss": group_chat_oauth_issuer(request),
        }
        if state:
            err_params["state"] = state
        return RedirectResponse(
            append_query_params(validated_redirect, err_params),
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    if code_challenge_method != "S256" or not is_valid_pkce_s256_challenge(
        code_challenge
    ):
        return HTMLResponse(
            render_oauth_error_html(
                "Missing security check",
                "This app must provide a valid PKCE S256 challenge to connect.",
            ),
            status_code=400,
            headers=HTML_SECURITY_HEADERS,
        )

    services = request.app.state.services
    try:
        room = await services.group_chat.default_room()
        await services.group_chat.ensure_kadan_participant(room.id)
        participants = await services.group_chat.list_participants(room.id)
    except ServiceError:
        return HTMLResponse(
            render_oauth_error_html(
                "Temporarily unavailable",
                "Kadan is temporarily unavailable. Try again in a moment.",
            ),
            status_code=503,
            headers=HTML_SECURITY_HEADERS,
        )

    external = [p for p in participants if p.kind == "external_agent"]
    action_url = f"{group_chat_oauth_issuer(request)}/authorize"
    redirect_host = urlsplit(validated_redirect).hostname

    hidden_fields = {
        "client_id": client_id.strip(),
        "redirect_uri": validated_redirect,
        "code_challenge": code_challenge.strip(),
        "code_challenge_method": "S256",
        "state": state,
        "scope": scope,
        "resource": resource or "",
    }

    mode = form.get("participant_mode", "new")
    participant_id: UUID | None = None
    try:
        if mode.startswith("existing:"):
            raw_pid = mode.split(":", 1)[1].strip()
            candidate_id = UUID(raw_pid)
            match = next(
                (
                    p
                    for p in external
                    if p.id == candidate_id and p.enabled and p.revoked_at is None
                ),
                None,
            )
            if match is None:
                raise ServiceError(
                    "That external agent is no longer active. Choose another agent or create a new one.",
                    400,
                    "participant_inactive",
                )
            participant_id = match.id
        else:
            display_name = form.get("display_name", "").strip()
            description = form.get("description", "").strip()
            if not display_name:
                raise ServiceError(
                    "Enter a display name for the new agent.", 400, "invalid_name"
                )
            created, _ = await services.group_chat.create_external_participant(
                room.id,
                display_name=display_name,
                description=description,
            )
            participant_id = created.id
    except (ValueError, ServiceError) as error:
        if isinstance(error, ServiceError) and error.status >= 500:
            return HTMLResponse(
                render_oauth_error_html(
                    "Temporarily unavailable",
                    "Kadan is temporarily unavailable. Try again in a moment.",
                ),
                status_code=503,
                headers=HTML_SECURITY_HEADERS,
            )
        return HTMLResponse(
            render_oauth_consent_html(
                action_url=action_url,
                client_name=client_name,
                room_title=room.title,
                external_participants=external,
                hidden_fields=hidden_fields,
                error_message=str(error),
                redirect_host=redirect_host,
            ),
            status_code=400,
            headers=html_security_headers(form_action_origins=[validated_redirect]),
        )

    try:
        raw_code = await oauth.issue_authorization_code(
            room_id=room.id,
            participant_id=participant_id,
            client_id=client_id.strip(),
            redirect_uri=validated_redirect,
            code_challenge=code_challenge.strip(),
            scope=scope,
            resource=resource,
        )
    except ServiceError:
        return HTMLResponse(
            render_oauth_error_html(
                "Temporarily unavailable",
                "Kadan is temporarily unavailable. Try again in a moment.",
            ),
            status_code=503,
            headers=HTML_SECURITY_HEADERS,
        )
    ok_params = {"code": raw_code, "iss": group_chat_oauth_issuer(request)}
    if state:
        ok_params["state"] = state
    return RedirectResponse(
        append_query_params(validated_redirect, ok_params),
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


# ── OAuth 2.1 Token Endpoint ─────────────────────────────────────────────────


@router.post("/api/group-chat/oauth/token")
async def post_group_chat_oauth_token(request: Request) -> JSONResponse:
    allowed, retry_after = _oauth_token_limiter(request).allow(_rate_limit_key(request))
    if not allowed:
        return _oauth_json_error(
            "temporarily_unavailable",
            "Too many token requests. Wait a moment and try again.",
            429,
            retry_after=retry_after,
        )

    try:
        form = await _parse_form_or_json(request)
    except ServiceError as error:
        return _oauth_json_error("invalid_request", str(error), error.status)

    grant_type = form.get("grant_type", "").strip()
    client_id = form.get("client_id", "").strip() or (
        _extract_basic_client_id(request) or ""
    )
    oauth = _oauth_service(request)

    try:
        if grant_type == "authorization_code":
            if not client_id:
                return _oauth_json_error("invalid_client", "Missing client_id.", 401)
            result = await oauth.exchange_authorization_code(
                code=form.get("code", ""),
                client_id=client_id,
                redirect_uri=form.get("redirect_uri", ""),
                code_verifier=form.get("code_verifier", ""),
                resource=form.get("resource") or None,
                expected_resource=group_chat_mcp_url(request),
            )
            return JSONResponse(
                result,
                status_code=200,
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )

        if grant_type == "refresh_token":
            result = await oauth.refresh_access_token(
                refresh_token=form.get("refresh_token", ""),
                client_id=client_id or None,
            )
            return JSONResponse(
                result,
                status_code=200,
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )

        return _oauth_json_error(
            "unsupported_grant_type",
            "Only authorization_code and refresh_token grants are supported.",
            400,
        )
    except ServiceError as error:
        if error.status >= 500:
            return _oauth_json_error(
                "server_error",
                "The server is temporarily unavailable. Try again in a moment.",
                503,
            )
        oauth_err = (
            error.code
            if error.code
            in {"invalid_grant", "invalid_client", "invalid_target", "invalid_request"}
            else "invalid_grant"
        )
        return _oauth_json_error(oauth_err, str(error), 400)
