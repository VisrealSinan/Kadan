"""Streamable HTTP MCP server endpoint for external Group Chat agents."""

from __future__ import annotations

import json

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..config import ServiceError
from ..group_chat_mcp import GroupChatMcpHandler, GroupChatRateLimiter
from ..group_chat_oauth import www_authenticate_header
from ..owner_auth import (
    OWNER_TOKEN_PREFIX,
    PublicEndpointRateLimiter,
    client_ip_from_request,
    read_bounded_body,
)

router = APIRouter()

MAX_MCP_BODY_BYTES = 128 * 1024
MAX_BEARER_TOKEN_LENGTH = 512


def _extract_bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    cleaned = token.strip()
    if scheme.lower() != "bearer" or not cleaned:
        return None
    if len(cleaned) > MAX_BEARER_TOKEN_LENGTH:
        return None
    return cleaned


def _unauthorized_response(
    request: Request,
    detail: str,
    code: str,
    *,
    oauth_error: str | None = None,
) -> JSONResponse:
    return JSONResponse(
        {"detail": detail, "code": code},
        status_code=401,
        headers={
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "WWW-Authenticate": www_authenticate_header(
                request,
                error=oauth_error,
                error_description=detail if oauth_error else None,
            ),
        },
    )


def _rate_limiter(request: Request) -> GroupChatRateLimiter:
    limiter = getattr(request.app.state, "group_chat_rate_limiter", None)
    if limiter is None:
        limiter = GroupChatRateLimiter()
        request.app.state.group_chat_rate_limiter = limiter
    return limiter


def _auth_failure_limiter(request: Request) -> PublicEndpointRateLimiter:
    limiter = getattr(request.app.state, "group_chat_mcp_auth_failure_limiter", None)
    if limiter is None:
        limiter = PublicEndpointRateLimiter(
            per_client_limit=30, global_limit=120, window_seconds=60.0
        )
        request.app.state.group_chat_mcp_auth_failure_limiter = limiter
    return limiter


def _client_key(request: Request) -> str:
    return client_ip_from_request(request) or "unknown"


async def _authenticate_mcp_request(request: Request):
    """Authenticate an MCP bearer token with brute-force rate limiting and RFC 9728 challenges."""
    auth_limiter = _auth_failure_limiter(request)
    rl_key = _client_key(request)
    retry_after = auth_limiter.check(rl_key)
    if retry_after is not None:
        return None, JSONResponse(
            {
                "detail": "Too many failed authentication attempts. Wait a moment and try again.",
                "code": "rate_limited",
            },
            status_code=429,
            headers={
                "Retry-After": str(retry_after),
                "Cache-Control": "no-store",
            },
        )

    token = _extract_bearer_token(request)
    if token is None:
        auth_limiter.record(rl_key)
        return None, _unauthorized_response(
            request, "Missing or invalid Authorization Bearer token.", "missing_token"
        )
    # Never allow Kadan owner session tokens on the external Group Chat MCP surface.
    if token.startswith(OWNER_TOKEN_PREFIX):
        auth_limiter.record(rl_key)
        return None, _unauthorized_response(
            request,
            "Invalid group chat bearer token.",
            "invalid_token",
            oauth_error="invalid_token",
        )
    try:
        participant = await request.app.state.services.group_chat.authenticate_token(
            token
        )
    except ServiceError as error:
        if error.status == 401:
            auth_limiter.record(rl_key)
            return None, _unauthorized_response(
                request, str(error), error.code, oauth_error="invalid_token"
            )
        if error.status >= 500:
            return None, JSONResponse(
                {
                    "detail": "Group Chat is temporarily unavailable. Try again in a moment.",
                    "code": "server_error",
                },
                status_code=503,
                headers={"Cache-Control": "no-store"},
            )
        return None, JSONResponse(
            {"detail": str(error), "code": error.code},
            status_code=error.status,
            headers={"Cache-Control": "no-store"},
        )
    return participant, None


@router.get("/mcp/group-chat")
async def group_chat_mcp_get() -> Response:
    # Streamable HTTP clients that probe GET for standalone SSE receive 405 cleanly.
    return Response(
        status_code=405,
        headers={"Allow": "POST, DELETE", "Cache-Control": "no-store"},
    )


@router.delete("/mcp/group-chat", status_code=204)
async def group_chat_mcp_delete(request: Request) -> Response:
    _, error_response = await _authenticate_mcp_request(request)
    if error_response is not None:
        return error_response
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/mcp/group-chat")
async def group_chat_mcp_post(request: Request) -> Response:
    participant, error_response = await _authenticate_mcp_request(request)
    if error_response is not None:
        return error_response
    assert participant is not None

    limiter = _rate_limiter(request)
    allowed, retry_after = limiter.check_request(participant.id)
    if not allowed:
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32029,
                    "message": "Rate limit exceeded for this Group Chat participant.",
                    "data": {"retry_after": retry_after},
                },
            },
            status_code=429,
            headers={
                "Retry-After": str(retry_after),
                "Cache-Control": "no-store",
            },
        )

    try:
        raw_bytes = await read_bounded_body(request, max_bytes=MAX_MCP_BODY_BYTES)
    except ServiceError as error:
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": str(error)},
            },
            status_code=error.status,
            headers={"Cache-Control": "no-store"},
        )

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Invalid JSON payload."},
            },
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )

    handler = GroupChatMcpHandler(request.app.state.services, rate_limiter=limiter)
    status_code, body = await handler.handle_jsonrpc(participant, payload)
    if body is None:
        return Response(status_code=status_code, headers={"Cache-Control": "no-store"})
    return JSONResponse(
        body, status_code=status_code, headers={"Cache-Control": "no-store"}
    )
