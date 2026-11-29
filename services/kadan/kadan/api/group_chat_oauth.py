"""OAuth 2.1 + PKCE + Dynamic Client Registration helpers for Kadan Group Chat MCP."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import ipaddress
import json
import re
import secrets
import socket
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from uuid import UUID

import httpx
from fastapi import Request

from .config import ServiceError
from .group_chat_client import hash_group_chat_token
from .owner_auth import is_public_funnel_request
from .pydantic_models.group_chat import GroupChatParticipant

if TYPE_CHECKING:
    from .services import LocalServices

OAUTH_SCOPE = "group_chat"
SUPPORTED_OAUTH_SCOPES = frozenset({OAUTH_SCOPE})
SUPPORTED_GRANT_TYPES = frozenset({"authorization_code", "refresh_token"})
SUPPORTED_RESPONSE_TYPES = frozenset({"code"})
AUTH_CODE_TTL_SECONDS = 300
ACCESS_TOKEN_TTL_SECONDS = 86400
REFRESH_TOKEN_TTL_SECONDS = 86400 * 30
OAUTH_CODE_PREFIX = "kdn_gcc_"
OAUTH_ACCESS_PREFIX = "kdn_gco_"
OAUTH_REFRESH_PREFIX = "kdn_gcr_"
OAUTH_CLIENT_PREFIX = "kdn_gcl_"
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_REDIRECT_URI_LENGTH = 2000
MAX_CLIENT_ID_LENGTH = 512
MAX_STATE_LENGTH = 512
CIMD_FETCH_TIMEOUT_SECONDS = 5.0
CIMD_MAX_BODY_BYTES = 32 * 1024
CIMD_CACHE_TTL_SECONDS = 300.0
CIMD_CACHE_MAX_ENTRIES = 64
PKCE_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PKCE_VERIFIER_RE = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")

_CIMD_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _first_header_value(value: str | None) -> str | None:
    if not value:
        return None
    first = value.split(",", 1)[0].strip()
    return first or None


def _sanitize_host_header(raw: str | None) -> str | None:
    value = _first_header_value(raw)
    if not value or len(value) > 255:
        return None
    if not _SAFE_HOST_RE.fullmatch(value):
        return None
    try:
        parsed = urlsplit(f"https://{value}")
        _ = parsed.port
    except ValueError:
        return None
    if not parsed.hostname or parsed.username or parsed.password:
        return None
    return value


def request_origin(request: Request) -> str:
    """Resolve the browser/external-facing scheme + host, honoring reverse-proxy headers.

    Never reads the untrusted Origin request header.
    """
    fwd_proto = (
        _first_header_value(request.headers.get("x-forwarded-proto")) or ""
    ).lower()
    if fwd_proto in {"http", "https"}:
        proto = fwd_proto
    elif is_public_funnel_request(request):
        proto = "https"
    else:
        raw_scheme = (request.url.scheme or "http").lower()
        proto = raw_scheme if raw_scheme in {"http", "https"} else "http"
    host = _sanitize_host_header(
        request.headers.get("x-forwarded-host")
    ) or _sanitize_host_header(request.headers.get("host"))
    if host:
        return f"{proto}://{host}"
    return ""


def request_mount_prefix(request: Request) -> str:
    root_path = str(request.scope.get("root_path", "") or "").rstrip("/")
    return root_path


def group_chat_mcp_url(request: Request) -> str:
    origin = request_origin(request)
    prefix = request_mount_prefix(request)
    return f"{origin}{prefix}/mcp/group-chat"


def group_chat_oauth_issuer(request: Request) -> str:
    origin = request_origin(request)
    prefix = request_mount_prefix(request)
    return f"{origin}{prefix}/api/group-chat/oauth"


def protected_resource_metadata_url(request: Request) -> str:
    origin = request_origin(request)
    prefix = request_mount_prefix(request)
    return f"{origin}/.well-known/oauth-protected-resource{prefix}/mcp/group-chat"


def www_authenticate_header(
    request: Request,
    *,
    error: str | None = None,
    error_description: str | None = None,
) -> str:
    parts = [
        f'resource_metadata="{protected_resource_metadata_url(request)}"',
        f'scope="{OAUTH_SCOPE}"',
    ]
    if error:
        parts.append(f'error="{error}"')
    if error_description:
        cleaned = error_description.replace('"', "'").replace("\n", " ").strip()
        parts.append(f'error_description="{cleaned}"')
    return "Bearer " + ", ".join(parts)


def protected_resource_metadata(request: Request) -> dict[str, Any]:
    return {
        "resource": group_chat_mcp_url(request),
        "authorization_servers": [group_chat_oauth_issuer(request)],
        "scopes_supported": [OAUTH_SCOPE],
        "bearer_methods_supported": ["header"],
    }


def authorization_server_metadata(request: Request) -> dict[str, Any]:
    issuer = group_chat_oauth_issuer(request)
    return {
        "issuer": issuer,
        "authorization_response_iss_parameter_supported": True,
        "authorization_endpoint": f"{issuer}/authorize",
        "token_endpoint": f"{issuer}/token",
        "registration_endpoint": f"{issuer}/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": [OAUTH_SCOPE],
        "client_id_metadata_document_supported": True,
    }


def _has_control_or_whitespace(value: str) -> bool:
    return any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in value)


def _effective_port(scheme: str, port: int | None) -> int:
    if port is not None:
        return port
    return 443 if scheme == "https" else 80


def validate_redirect_uri(uri: str) -> str:
    cleaned = uri.strip()
    if (
        not cleaned
        or len(cleaned) > MAX_REDIRECT_URI_LENGTH
        or _has_control_or_whitespace(cleaned)
    ):
        raise ServiceError(
            "Redirect URI must be a valid HTTPS URL (or loopback HTTP for local testing).",
            400,
            "invalid_redirect_uri",
        )
    parsed = urlsplit(cleaned)
    try:
        _ = parsed.port
    except ValueError as error:
        raise ServiceError(
            "Redirect URI contains an invalid port.",
            400,
            "invalid_redirect_uri",
        ) from error
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.netloc
        or not parsed.hostname
    ):
        raise ServiceError(
            "Redirect URI must be a valid HTTPS URL (or loopback HTTP for local testing).",
            400,
            "invalid_redirect_uri",
        )
    if parsed.fragment:
        raise ServiceError(
            "Redirect URI must not contain a fragment.",
            400,
            "invalid_redirect_uri",
        )
    if parsed.username or parsed.password:
        raise ServiceError(
            "Redirect URI must not embed credentials.",
            400,
            "invalid_redirect_uri",
        )
    if parsed.scheme == "http" and parsed.hostname.lower() not in LOOPBACK_HOSTS:
        raise ServiceError(
            "Redirect URI must use HTTPS unless targeting localhost.",
            400,
            "invalid_redirect_uri",
        )
    return cleaned


def _is_non_public_host(hostname: str) -> bool:
    lowered = hostname.strip().lower().rstrip(".")
    if "%" in lowered:
        lowered = lowered.split("%", 1)[0]
    if not lowered or lowered == "localhost" or lowered.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(lowered)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return (
        not addr.is_global
        or addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_unspecified
        or addr.is_multicast
        or addr.is_reserved
    )


def is_cimd_client_id(client_id: str) -> bool:
    """True when client_id is a valid public HTTPS URL (MCP Client ID Metadata Document)."""
    cleaned = client_id.strip()
    if (
        not cleaned
        or len(cleaned) > MAX_CLIENT_ID_LENGTH
        or _has_control_or_whitespace(cleaned)
    ):
        return False
    parsed = urlsplit(cleaned)
    try:
        _ = parsed.port
    except ValueError:
        return False
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or not parsed.hostname
        or not parsed.path
        or parsed.path == "/"
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        return False
    if _is_non_public_host(parsed.hostname):
        return False
    segments = parsed.path.split("/")
    return not any(seg in {".", ".."} for seg in segments)


def is_valid_pkce_s256_challenge(code_challenge: str) -> bool:
    """RFC 7636 S256 code_challenge is BASE64URL(SHA256(verifier)): 43 base64url chars."""
    return isinstance(code_challenge, str) and bool(
        PKCE_CHALLENGE_RE.fullmatch(code_challenge.strip())
    )


def verify_pkce_s256(code_verifier: str, code_challenge: str) -> bool:
    if not isinstance(code_verifier, str) or not isinstance(code_challenge, str):
        return False
    if not PKCE_VERIFIER_RE.fullmatch(code_verifier):
        return False
    if not PKCE_CHALLENGE_RE.fullmatch(code_challenge):
        return False
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, code_challenge)


def validate_oauth_scope(raw_scope: str | None) -> str:
    if raw_scope is None or not raw_scope.strip():
        return OAUTH_SCOPE
    tokens = raw_scope.strip().split()
    if not tokens or any(token not in SUPPORTED_OAUTH_SCOPES for token in tokens):
        raise ServiceError(
            "Only the group_chat scope is supported.",
            400,
            "invalid_scope",
        )
    return OAUTH_SCOPE


def validate_oauth_state(raw_state: str | None) -> str:
    if not raw_state:
        return ""
    if len(raw_state) > MAX_STATE_LENGTH or any(
        ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw_state
    ):
        raise ServiceError("Invalid OAuth state parameter.", 400, "invalid_request")
    return raw_state


def append_query_params(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    existing = parts.query
    added = urlencode(params)
    query = f"{existing}&{added}" if existing else added
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _normalize_resource_url(url: str | None) -> str | None:
    if not url:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return cleaned.rstrip("/")
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return urlunsplit((scheme, netloc, path, "", ""))


def validate_oauth_resource(resource: str | None, expected_resource: str) -> str | None:
    if resource is None or not resource.strip():
        return None
    normalized = _normalize_resource_url(resource)
    expected = _normalize_resource_url(expected_resource)
    if not normalized or not expected or normalized != expected:
        raise ServiceError(
            "Requested resource does not match Kadan Group Chat MCP.",
            400,
            "invalid_target",
        )
    return normalized


def _sanitize_client_name(raw: Any) -> str:
    if not isinstance(raw, str):
        return "ChatGPT"
    cleaned = "".join(ch for ch in raw if ord(ch) >= 0x20 and ord(ch) != 0x7F).strip()
    return cleaned[:256] if cleaned else "ChatGPT"


def _cimd_redirect_matches(requested_uri: str, registered_uri: str) -> bool:
    """Match a requested redirect URI against a CIMD-declared redirect URI.

    Supports exact matching for all URIs plus RFC 8252 §7.3 dynamic loopback
    ports (e.g. ``http://127.0.0.1:54321/callback`` matching declared
    ``http://127.0.0.1/callback`` or ``http://localhost/callback``).
    """
    if requested_uri == registered_uri:
        return True
    req = urlsplit(requested_uri)
    reg = urlsplit(registered_uri)
    if req.scheme.lower() != "http" or reg.scheme.lower() != "http":
        return False
    req_host = (req.hostname or "").lower()
    reg_host = (reg.hostname or "").lower()
    if req_host not in LOOPBACK_HOSTS or req_host != reg_host:
        return False
    try:
        reg_port = reg.port
        _ = req.port
    except ValueError:
        return False
    if reg_port is not None:
        return False
    return req.path == reg.path and req.query == reg.query


async def _ensure_public_dns_host(hostname: str, port: int) -> None:
    """Reject hostnames that resolve to loopback, private, link-local, or reserved IPs."""
    if _is_non_public_host(hostname):
        raise ServiceError(
            "This app's metadata address is not a public HTTPS host.",
            400,
            "invalid_client",
        )
    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo, hostname, port, 0, socket.SOCK_STREAM
        )
    except OSError as error:
        raise ServiceError(
            "Could not reach this app's metadata document.",
            400,
            "invalid_client",
        ) from error
    if not infos:
        raise ServiceError(
            "Could not resolve this app's metadata address.",
            400,
            "invalid_client",
        )
    for info in infos:
        ip_str = str(info[4][0])
        if _is_non_public_host(ip_str):
            raise ServiceError(
                "This app's metadata address resolves to a private network.",
                400,
                "invalid_client",
            )


async def fetch_cimd_metadata(client_id: str) -> dict[str, Any]:
    """Fetch and validate an OAuth Client ID Metadata Document with SSRF and size guards."""
    now = time.monotonic()
    cached = _CIMD_CACHE.get(client_id)
    if cached is not None and (now - cached[0]) < CIMD_CACHE_TTL_SECONDS:
        return cached[1]

    parsed = urlsplit(client_id)
    hostname = (parsed.hostname or "").lower()
    port = _effective_port("https", parsed.port)
    await _ensure_public_dns_host(hostname, port)

    try:
        async with (
            httpx.AsyncClient(
                timeout=httpx.Timeout(CIMD_FETCH_TIMEOUT_SECONDS, connect=3.0),
                follow_redirects=False,
                trust_env=False,
            ) as http_client,
            http_client.stream(
                "GET",
                client_id,
                headers={"Accept": "application/json"},
            ) as response,
        ):
            if response.status_code != 200:
                raise ServiceError(
                    "Could not load this app's sign-in metadata.",
                    400,
                    "invalid_client",
                )
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                if not chunk:
                    continue
                total += len(chunk)
                if total > CIMD_MAX_BODY_BYTES:
                    raise ServiceError(
                        "This app's sign-in metadata document is too large.",
                        400,
                        "invalid_client",
                    )
                chunks.append(chunk)
            raw = b"".join(chunks)
    except ServiceError:
        raise
    except httpx.HTTPError as error:
        raise ServiceError(
            "Could not reach this app's sign-in metadata.",
            400,
            "invalid_client",
        ) from error

    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise ServiceError(
            "This app's sign-in metadata is not valid JSON.",
            400,
            "invalid_client",
        ) from error
    if not isinstance(doc, dict):
        raise ServiceError(
            "This app's sign-in metadata must be a JSON object.",
            400,
            "invalid_client",
        )

    if len(_CIMD_CACHE) >= CIMD_CACHE_MAX_ENTRIES:
        oldest_key = min(_CIMD_CACHE, key=lambda k: _CIMD_CACHE[k][0])
        _CIMD_CACHE.pop(oldest_key, None)
    _CIMD_CACHE[client_id] = (now, doc)
    return doc


def _validate_cimd_document(
    client_id: str, validated_redirect: str, doc: dict[str, Any]
) -> str:
    """Validate a CIMD JSON payload and return the sanitized client display name."""
    if str(doc.get("client_id") or "").strip() != client_id:
        raise ServiceError(
            "This app's metadata does not match its client identifier.",
            400,
            "invalid_client",
        )
    auth_method = doc.get("token_endpoint_auth_method")
    auth_methods = doc.get("token_endpoint_auth_methods_supported")
    if (
        auth_method is not None
        and auth_method != "none"
        and not (isinstance(auth_methods, list) and "none" in auth_methods)
    ):
        raise ServiceError(
            "Only public PKCE apps are supported for Group Chat sign-in.",
            400,
            "invalid_client",
        )
    raw_redirects = doc.get("redirect_uris")
    if not isinstance(raw_redirects, list) or not raw_redirects:
        raise ServiceError(
            "This app's metadata does not declare any redirect addresses.",
            400,
            "invalid_redirect_uri",
        )
    matched = False
    for item in raw_redirects:
        if not isinstance(item, str):
            continue
        try:
            declared = validate_redirect_uri(item)
        except ServiceError:
            continue
        if _cimd_redirect_matches(validated_redirect, declared):
            matched = True
            break
    if not matched:
        raise ServiceError(
            "The redirect address is not listed in this app's metadata.",
            400,
            "invalid_redirect_uri",
        )
    client_host = (urlsplit(client_id).hostname or "").lower()
    fallback = (
        "ChatGPT"
        if client_host in {"chatgpt.com", "openai.com"}
        or client_host.endswith((".chatgpt.com", ".openai.com"))
        else client_host
    )
    return _sanitize_client_name(doc.get("client_name") or fallback)


class GroupChatOAuthService:
    """Kadan OAuth 2.1 authorization server backed by Tsuchi durable storage."""

    def __init__(
        self,
        services: LocalServices,
        *,
        cimd_fetcher: Callable[[str], Awaitable[dict[str, Any]]] | None = None,
    ):
        self.services = services
        self._cimd_fetcher = cimd_fetcher or fetch_cimd_metadata

    async def register_client(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_redirects = payload.get("redirect_uris")
        if (
            not isinstance(raw_redirects, list)
            or not raw_redirects
            or len(raw_redirects) > 20
        ):
            raise ServiceError(
                "redirect_uris must be a non-empty list of valid redirect URLs.",
                400,
                "invalid_client_metadata",
            )
        redirect_uris: list[str] = []
        seen_redirects: set[str] = set()
        for item in raw_redirects:
            if not isinstance(item, str):
                raise ServiceError(
                    "Each redirect_uri must be a string.",
                    400,
                    "invalid_redirect_uri",
                )
            validated = validate_redirect_uri(item)
            if validated not in seen_redirects:
                seen_redirects.add(validated)
                redirect_uris.append(validated)

        auth_method = payload.get("token_endpoint_auth_method")
        if auth_method is not None and auth_method != "none":
            raise ServiceError(
                "Only public PKCE clients (token_endpoint_auth_method='none') are supported.",
                400,
                "invalid_client_metadata",
            )

        grant_types = payload.get("grant_types")
        if grant_types is not None and (
            not isinstance(grant_types, list)
            or not grant_types
            or any(
                not isinstance(g, str) or g not in SUPPORTED_GRANT_TYPES
                for g in grant_types
            )
            or "authorization_code" not in grant_types
        ):
            raise ServiceError(
                "Unsupported grant_types in client registration.",
                400,
                "invalid_client_metadata",
            )

        response_types = payload.get("response_types")
        if response_types is not None and (
            not isinstance(response_types, list)
            or not response_types
            or any(
                not isinstance(rt, str) or rt not in SUPPORTED_RESPONSE_TYPES
                for rt in response_types
            )
        ):
            raise ServiceError(
                "Unsupported response_types in client registration.",
                400,
                "invalid_client_metadata",
            )

        raw_scope = payload.get("scope")
        if raw_scope is not None:
            if not isinstance(raw_scope, str):
                raise ServiceError(
                    "scope must be a string.",
                    400,
                    "invalid_client_metadata",
                )
            validate_oauth_scope(raw_scope)

        client_name = _sanitize_client_name(payload.get("client_name"))
        client_id = OAUTH_CLIENT_PREFIX + secrets.token_urlsafe(24)
        saved = await self.services.json_request(
            "Tsuchi",
            "POST",
            "/api/group-chat/oauth/clients",
            json={
                "client_id": client_id,
                "client_name": client_name,
                "redirect_uris": redirect_uris,
                "token_endpoint_auth_method": "none",
            },
        )
        issued_at = int(datetime.now(UTC).timestamp())
        return {
            "client_id": saved["client_id"],
            "client_name": saved["client_name"],
            "redirect_uris": saved["redirect_uris"],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "client_id_issued_at": issued_at,
        }

    async def resolve_client(
        self, client_id: str, redirect_uri: str
    ) -> tuple[str, str]:
        """Validate client_id + redirect_uri; returns (client_name, validated_redirect_uri)."""
        cleaned_id = client_id.strip()
        if (
            not cleaned_id
            or len(cleaned_id) > MAX_CLIENT_ID_LENGTH
            or _has_control_or_whitespace(cleaned_id)
        ):
            raise ServiceError("Missing or invalid client_id.", 400, "invalid_client")
        validated_redirect = validate_redirect_uri(redirect_uri)

        if cleaned_id.startswith(OAUTH_CLIENT_PREFIX) or not is_cimd_client_id(
            cleaned_id
        ):
            # Reject path-traversal attempts before querying Tsuchi.
            if "/" in cleaned_id or "\\" in cleaned_id or ".." in cleaned_id:
                raise ServiceError(
                    "This app is not registered with Kadan Group Chat.",
                    400,
                    "invalid_client",
                )
            try:
                record = await self.services.json_request(
                    "Tsuchi",
                    "GET",
                    f"/api/group-chat/oauth/clients/{quote(cleaned_id, safe='')}",
                )
                allowed = record.get("redirect_uris") or []
                if validated_redirect not in allowed:
                    raise ServiceError(
                        "The redirect address does not match this client's registration.",
                        400,
                        "invalid_redirect_uri",
                    )
                return str(record.get("client_name") or "ChatGPT"), validated_redirect
            except ServiceError as error:
                if error.status != 404:
                    raise

        if is_cimd_client_id(cleaned_id):
            client_parts = urlsplit(cleaned_id)
            redirect_parts = urlsplit(validated_redirect)
            client_host = (client_parts.hostname or "").lower()
            redirect_host = (redirect_parts.hostname or "").lower()
            same_https_origin = (
                redirect_parts.scheme == "https"
                and redirect_host == client_host
                and _effective_port("https", redirect_parts.port)
                == _effective_port("https", client_parts.port)
            )
            if same_https_origin:
                label = (
                    "ChatGPT"
                    if client_host in {"chatgpt.com", "openai.com"}
                    or client_host.endswith((".chatgpt.com", ".openai.com"))
                    else client_host
                )
                return label, validated_redirect
            doc = await self._cimd_fetcher(cleaned_id)
            client_name = _validate_cimd_document(cleaned_id, validated_redirect, doc)
            return client_name, validated_redirect

        raise ServiceError(
            "This app is not registered with Kadan Group Chat.",
            400,
            "invalid_client",
        )

    async def issue_authorization_code(
        self,
        *,
        room_id: UUID,
        participant_id: UUID,
        client_id: str,
        redirect_uri: str,
        code_challenge: str,
        scope: str,
        resource: str | None,
    ) -> str:
        raw_code = OAUTH_CODE_PREFIX + secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + timedelta(seconds=AUTH_CODE_TTL_SECONDS)
        await self.services.json_request(
            "Tsuchi",
            "POST",
            "/api/group-chat/oauth/codes",
            json={
                "code_hash": hash_group_chat_token(raw_code),
                "room_id": str(room_id),
                "participant_id": str(participant_id),
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "scope": scope or OAUTH_SCOPE,
                "resource": resource,
                "expires_at": expires_at.isoformat(),
            },
        )
        return raw_code

    async def exchange_authorization_code(
        self,
        *,
        code: str,
        client_id: str,
        redirect_uri: str,
        code_verifier: str,
        resource: str | None,
        expected_resource: str,
    ) -> dict[str, Any]:
        if not code.strip():
            raise ServiceError("Missing authorization code.", 400, "invalid_grant")
        consumed = await self.services.json_request(
            "Tsuchi",
            "POST",
            "/api/group-chat/oauth/codes/consume",
            json={"code_hash": hash_group_chat_token(code.strip())},
        )
        if not hmac.compare_digest(str(consumed["client_id"]), client_id.strip()):
            raise ServiceError(
                "client_id does not match the authorization code.",
                400,
                "invalid_grant",
            )
        if not hmac.compare_digest(str(consumed["redirect_uri"]), redirect_uri.strip()):
            raise ServiceError(
                "redirect_uri does not match the authorization code.",
                400,
                "invalid_grant",
            )
        if not verify_pkce_s256(code_verifier, consumed["code_challenge"]):
            raise ServiceError(
                "PKCE code_verifier verification failed.",
                400,
                "invalid_grant",
            )
        validated_resource = validate_oauth_resource(resource, expected_resource)
        stored_resource = consumed.get("resource")
        if stored_resource:
            normalized_stored = validate_oauth_resource(
                str(stored_resource), expected_resource
            )
            if validated_resource and validated_resource != normalized_stored:
                raise ServiceError(
                    "Requested resource does not match authorization request.",
                    400,
                    "invalid_target",
                )

        now = datetime.now(UTC)
        raw_access = OAUTH_ACCESS_PREFIX + secrets.token_urlsafe(32)
        raw_refresh = OAUTH_REFRESH_PREFIX + secrets.token_urlsafe(32)
        access_expires_at = now + timedelta(seconds=ACCESS_TOKEN_TTL_SECONDS)
        refresh_expires_at = now + timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS)
        scope = str(consumed.get("scope") or OAUTH_SCOPE)
        await self.services.json_request(
            "Tsuchi",
            "POST",
            "/api/group-chat/oauth/tokens",
            json={
                "room_id": consumed["room_id"],
                "participant_id": consumed["participant_id"],
                "client_id": consumed["client_id"],
                "scope": scope,
                "resource": consumed.get("resource") or expected_resource,
                "access_token_hash": hash_group_chat_token(raw_access),
                "refresh_token_hash": hash_group_chat_token(raw_refresh),
                "access_expires_at": access_expires_at.isoformat(),
                "refresh_expires_at": refresh_expires_at.isoformat(),
            },
        )
        return {
            "access_token": raw_access,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
            "refresh_token": raw_refresh,
            "scope": scope,
        }

    async def refresh_access_token(
        self,
        *,
        refresh_token: str,
        client_id: str | None,
    ) -> dict[str, Any]:
        if not refresh_token.strip():
            raise ServiceError("Missing refresh_token.", 400, "invalid_grant")
        now = datetime.now(UTC)
        raw_access = OAUTH_ACCESS_PREFIX + secrets.token_urlsafe(32)
        raw_refresh = OAUTH_REFRESH_PREFIX + secrets.token_urlsafe(32)
        access_expires_at = now + timedelta(seconds=ACCESS_TOKEN_TTL_SECONDS)
        refresh_expires_at = now + timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS)
        refreshed = await self.services.json_request(
            "Tsuchi",
            "POST",
            "/api/group-chat/oauth/tokens/refresh",
            json={
                "refresh_token_hash": hash_group_chat_token(refresh_token.strip()),
                "client_id": client_id.strip() if client_id else None,
                "new_access_token_hash": hash_group_chat_token(raw_access),
                "new_refresh_token_hash": hash_group_chat_token(raw_refresh),
                "access_expires_at": access_expires_at.isoformat(),
                "refresh_expires_at": refresh_expires_at.isoformat(),
            },
        )
        return {
            "access_token": raw_access,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
            "refresh_token": raw_refresh,
            "scope": str(refreshed.get("scope") or OAUTH_SCOPE),
        }


def render_oauth_error_html(title: str, detail: str) -> str:
    safe_title = html.escape(title)
    safe_detail = html.escape(detail)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title} — Kadan Group Chat</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #111214; color: #f3f4f6; margin: 0; padding: 32px 16px; display: grid; place-items: center; min-height: 100vh; box-sizing: border-box; }}
    .card {{ width: 100%; max-width: 460px; background: #1a1c20; border: 1px solid #2b2f38; border-radius: 14px; padding: 24px; }}
    h1 {{ margin: 0 0 10px; font-size: 20px; }}
    p {{ margin: 0; color: #b7becb; line-height: 1.5; }}
  </style>
</head>
<body>
  <main class="card">
    <h1>{safe_title}</h1>
    <p>{safe_detail}</p>
  </main>
</body>
</html>"""


def render_oauth_consent_html(
    *,
    action_url: str,
    client_name: str,
    room_title: str,
    external_participants: list[GroupChatParticipant],
    hidden_fields: dict[str, str],
    error_message: str | None = None,
    redirect_host: str | None = None,
) -> str:
    safe_action = html.escape(action_url, quote=True)
    safe_client = html.escape(client_name)
    safe_room = html.escape(room_title)
    redirect_note = (
        f" After you approve, your browser returns to <strong>{html.escape(redirect_host)}</strong>."
        if redirect_host
        else ""
    )
    active_externals = [
        p for p in external_participants if p.enabled and p.revoked_at is None
    ]
    hidden_inputs = "\n".join(
        f'<input type="hidden" name="{html.escape(k, quote=True)}" value="{html.escape(v, quote=True)}" />'
        for k, v in hidden_fields.items()
    )
    existing_options = ""
    for item in active_externals:
        pid = html.escape(str(item.id), quote=True)
        name = html.escape(item.display_name)
        handle = html.escape(item.handle)
        desc = html.escape(item.description)
        desc_html = f'<small class="desc">{desc}</small>' if desc else ""
        existing_options += (
            f'<label class="choice">'
            f'<input type="radio" name="participant_mode" value="existing:{pid}" />'
            f'<span><strong>{name}</strong> <span class="handle">@{handle}</span>{desc_html}</span>'
            f"</label>"
        )

    error_banner = (
        f'<div class="error" role="alert">{html.escape(error_message)}</div>'
        if error_message
        else ""
    )
    default_name = html.escape(
        "Dot" if client_name.lower() == "chatgpt" else client_name, quote=True
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Connect {safe_client} to Kadan Group Chat</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #111214; color: #f3f4f6; margin: 0; padding: 32px 16px; display: grid; place-items: center; min-height: 100vh; box-sizing: border-box; }}
    .card {{ width: 100%; max-width: 480px; background: #1a1c20; border: 1px solid #2b2f38; border-radius: 14px; padding: 24px; box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35); }}
    h1 {{ margin: 0 0 8px; font-size: 20px; }}
    p.lead {{ margin: 0 0 18px; color: #b7becb; line-height: 1.5; font-size: 14px; }}
    .error {{ background: rgba(220, 38, 38, 0.16); border: 1px solid rgba(248, 113, 113, 0.4); color: #fecaca; border-radius: 8px; padding: 10px 12px; margin-bottom: 14px; font-size: 13px; }}
    fieldset {{ border: 0; padding: 0; margin: 0 0 16px; display: grid; gap: 8px; }}
    legend {{ font-size: 13px; font-weight: 600; color: #d1d5db; margin-bottom: 8px; }}
    .choice {{ display: flex; align-items: flex-start; gap: 10px; padding: 10px 12px; border: 1px solid #2e333e; border-radius: 10px; background: #14161a; cursor: pointer; }}
    .choice:has(input:checked) {{ border-color: #60a5fa; background: rgba(96, 165, 250, 0.08); }}
    .choice input {{ margin-top: 3px; }}
    .choice span {{ display: grid; gap: 2px; font-size: 14px; }}
    .handle {{ color: #9ca3af; font-weight: 400; font-size: 13px; }}
    .desc {{ color: #9ca3af; font-size: 12px; }}
    .new-fields {{ display: grid; gap: 10px; margin: 12px 0 18px; padding: 12px; border-radius: 10px; background: #14161a; border: 1px solid #262a33; }}
    .new-fields label {{ display: grid; gap: 5px; font-size: 13px; color: #d1d5db; }}
    .new-fields input[type="text"] {{ background: #0f1115; color: #f3f4f6; border: 1px solid #353b48; border-radius: 8px; padding: 8px 10px; font-size: 14px; }}
    .actions {{ display: flex; gap: 10px; justify-content: flex-end; margin-top: 18px; }}
    button {{ border-radius: 9px; padding: 10px 16px; font-size: 14px; font-weight: 600; cursor: pointer; border: 1px solid #353b48; background: #232730; color: #f3f4f6; }}
    button.primary {{ background: #2563eb; border-color: #2563eb; color: #fff; }}
    button.primary:hover {{ background: #1d4ed8; }}
    button:hover {{ filter: brightness(1.08); }}
    .note {{ margin-top: 14px; font-size: 12px; color: #9ca3af; line-height: 1.45; }}
  </style>
</head>
<body>
  <main class="card">
    <h1>Connect {safe_client} to {safe_room}</h1>
    <p class="lead">
      Choose which agent identity <strong>{safe_client}</strong> will use in Kadan Group Chat.
      You can pause or revoke access at any time from Participants &amp; Connections.{redirect_note}
    </p>
    {error_banner}
    <form method="post" action="{safe_action}">
      {hidden_inputs}
      <fieldset>
        <legend>Agent identity</legend>
        <label class="choice">
          <input type="radio" name="participant_mode" value="new" checked />
          <span><strong>Create a new external agent</strong><small class="desc">Adds a new participant to Group Chat for this connection.</small></span>
        </label>
        {existing_options}
      </fieldset>
      <div class="new-fields" id="new-agent-fields">
        <label>
          Display name
          <input type="text" name="display_name" value="{default_name}" maxlength="200" placeholder="e.g. Dot" />
        </label>
        <label>
          Short role description (optional)
          <input type="text" name="description" value="" maxlength="500" placeholder="e.g. ChatGPT research teammate" />
        </label>
      </div>
      <div class="actions">
        <button type="submit" name="decision" value="deny">Cancel</button>
        <button type="submit" name="decision" value="approve" class="primary">Connect agent</button>
      </div>
      <p class="note">
        Connected agents can join Group Chat, have a private 1-on-1 chat with you, post replies as their chosen identity, and receive wake-ups when tagged.
      </p>
    </form>
  </main>
  <script>
    (function () {{
      var box = document.getElementById("new-agent-fields");
      function sync() {{
        var selected = document.querySelector('input[name="participant_mode"]:checked');
        if (box) box.style.display = selected && selected.value === "new" ? "grid" : "none";
      }}
      document.querySelectorAll('input[name="participant_mode"]').forEach(function (el) {{
        el.addEventListener("change", sync);
      }});
      sync();
    }})();
  </script>
</body>
</html>"""
