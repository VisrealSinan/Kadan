"""Model-free unit tests for zero-config DuckDuckGo web search/fetch, SSRF guards,
base-only weight enforcement, and Hikari Decision privacy gating.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from kadan.api.config import ServiceError
from kadan.runner.agent_inference import AgentInference
from kadan.runner.tools import (
    ALL_TOOLS,
    CONVERSATION_TOOLS,
    WEB_TOOLS,
    WEB_TOOLS_BY_NAME,
)
from kadan.runner.tools.web import (
    DUCKDUCKGO_HTML_URL,
    DUCKDUCKGO_LITE_URL,
    AsyncRateLimiter,
    WebAccessBlockedError,
    WebAuditEvent,
    WebFetchArguments,
    WebResearchClient,
    WebSearchArguments,
    WebSearchService,
    check_base_weights_catalog,
    deterministic_privacy_check,
    ensure_base_weights_for_web,
    extract_readable_markdown,
    parse_duckduckgo_results,
    unwrap_duckduckgo_url,
    validate_public_url,
    web_fetch,
    web_search,
)


def _catalog(
    *,
    selected_model_id: str | None = "inkling-2-mini-iq4-nl",
    models: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if models is None:
        models = [
            {
                "id": "inkling-2-mini-iq4-nl",
                "kind": "llm",
                "status": "complete",
                "inference_available": True,
                "context_limit": 65536,
            }
        ]
    return {"selected_model_id": selected_model_id, "models": models}


def _make_hikari_inference(
    *,
    catalog: dict[str, Any] | None = None,
    decision_scores: dict[str, float] | list[dict[str, float]] | None = None,
    decision_status: int = 200,
    completion_text: str | None = None,
    recorded_requests: list[dict[str, Any]] | None = None,
) -> tuple[AgentInference, httpx.AsyncClient]:
    """Create a mocked local Hikari AgentInference client without real inference."""
    models_payload = catalog if catalog is not None else _catalog()
    score_queue: list[dict[str, float]] = (
        list(decision_scores)
        if isinstance(decision_scores, list)
        else [
            decision_scores
            if decision_scores is not None
            else {"is_public_topic_only": 0.96, "contains_private_data": 0.03}
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            if recorded_requests is not None:
                recorded_requests.append(
                    {"path": "/v1/models", "method": request.method}
                )
            return httpx.Response(200, json=models_payload)

        if request.url.path == "/v1/decisions":
            body = json.loads(request.content.decode("utf-8"))
            if recorded_requests is not None:
                recorded_requests.append({"path": "/v1/decisions", "body": body})
            if decision_status != 200:
                return httpx.Response(
                    decision_status, json={"detail": "Decision unavailable"}
                )
            current = score_queue.pop(0) if len(score_queue) > 1 else score_queue[0]
            answers = [
                {"key": key, "type": "Noul", "value": value}
                for key, value in current.items()
            ]
            return httpx.Response(200, json={"answers": answers})

        if request.url.path == "/v1/chat/completions":
            body = json.loads(request.content.decode("utf-8"))
            if recorded_requests is not None:
                recorded_requests.append({"path": "/v1/chat/completions", "body": body})
            reply = completion_text or "python asyncio guide"
            sse = (
                f"data: {json.dumps({'choices': [{'delta': {'role': 'assistant', 'content': reply}, 'finish_reason': 'stop'}]})}\n\n"
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse.encode("utf-8"),
            )

        return httpx.Response(404, json={"detail": "Not found"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AgentInference(client, "http://hikari.local"), client


async def _public_dns(host: str, port: int) -> list[str]:
    del host, port
    return ["93.184.216.34"]


# ── 1. DuckDuckGo HTML & Lite parsing ────────────────────────────────────────


def test_unwrap_duckduckgo_url_variants_and_rejections():
    assert (
        unwrap_duckduckgo_url(
            "//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2Flibrary%2Fasyncio.html%3Fq%3Da%2520b&rut=abc"
        )
        == "https://docs.python.org/3/library/asyncio.html?q=a%20b"
    )
    assert (
        unwrap_duckduckgo_url("/l/?uddg=https%3A%2F%2Fexample.com%2Fguide&rut=xyz")
        == "https://example.com/guide"
    )
    assert (
        unwrap_duckduckgo_url("https://example.org/direct")
        == "https://example.org/direct"
    )
    # Ads and non-HTTP(S) schemes must be rejected.
    assert (
        unwrap_duckduckgo_url("https://duckduckgo.com/y.js?ad_domain=spam.com") is None
    )
    assert (
        unwrap_duckduckgo_url(
            "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fspam.com&ad_provider=bing"
        )
        is None
    )
    assert unwrap_duckduckgo_url("/l/?uddg=javascript%3Aalert(1)") is None
    assert unwrap_duckduckgo_url("/l/?uddg=file%3A%2F%2F%2Fetc%2Fpasswd") is None
    assert unwrap_duckduckgo_url("https://user:pass@example.com/path") is None


def test_parse_duckduckgo_html_unwraps_uddg_skips_ads_and_deduplicates():
    sample_html = """
    <html><body>
      <div class="result results_links results_links_deep result--ad">
        <a class="result__a" href="https://duckduckgo.com/y.js?ad_domain=ad.example">Sponsored Ad</a>
        <a class="result__snippet">Buy stuff now</a>
      </div>
      <div class="result results_links results_links_deep web-result">
        <h2 class="result__title">
          <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2Flibrary%2Fasyncio.html&amp;rut=123">
            <b>asyncio</b> &mdash; Asynchronous I/O
          </a>
        </h2>
        <a class="result__snippet">Write concurrent code using <br><b>async/await</b> syntax.</a>
      </div>
      <div class="result results_links results_links_deep web-result">
        <a class="result__a" href="/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2Flibrary%2Fasyncio.html&amp;rut=456">
          Duplicate Asyncio Link
        </a>
        <div class="result__snippet">Should be deduplicated.</div>
      </div>
      <div class="result results_links results_links_deep web-result">
        <a class="result__a" href="https://peps.python.org/pep-0492/">PEP 492 &amp; Coroutines</a>
        <div class="result__snippet">Coroutines with async and await syntax.</div>
      </div>
    </body></html>
    """
    results = parse_duckduckgo_results(sample_html, max_results=5)
    assert len(results) == 2
    assert results[0].title == "asyncio — Asynchronous I/O"
    assert results[0].url == "https://docs.python.org/3/library/asyncio.html"
    assert results[0].snippet == "Write concurrent code using async/await syntax."
    assert results[1].title == "PEP 492 & Coroutines"
    assert results[1].url == "https://peps.python.org/pep-0492/"
    assert results[1].snippet == "Coroutines with async and await syntax."

    capped = parse_duckduckgo_results(sample_html, max_results=1)
    assert len(capped) == 1


def test_parse_duckduckgo_lite_markup():
    lite_html = """
    <html><body><table>
      <tr class="result-sponsored">
        <td><a class="result-link" href="https://duckduckgo.com/y.js?x=1">Ad Result</a></td>
      </tr>
      <tr>
        <td><a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Frust-lang.org%2F" class="result-link">Rust Programming Language</a></td>
      </tr>
      <tr>
        <td class="result-snippet">A language empowering everyone to build reliable software.</td>
      </tr>
    </table></body></html>
    """
    results = parse_duckduckgo_results(lite_html, max_results=5)
    assert len(results) == 1
    assert results[0].title == "Rust Programming Language"
    assert results[0].url == "https://rust-lang.org/"
    assert "reliable software" in results[0].snippet


def test_extract_readable_markdown_strips_scripts_and_truncates():
    html = """
    <html>
      <head>
        <title>Asyncio &amp; Friends</title>
        <style>body { color: red; }</style>
        <script>console.log("secret script");</script>
      </head>
      <body>
        <h1>Main Heading</h1>
        <p>First paragraph with <code>await</code> keyword.</p>
        <ul><li>Item one</li><li>Item two</li></ul>
        <svg><text>hidden vector</text></svg>
        <noscript>Enable JavaScript</noscript>
      </body>
    </html>
    """
    title, md, truncated = extract_readable_markdown(html, max_chars=500)
    assert title == "Asyncio & Friends"
    assert truncated is False
    assert "# Main Heading" in md
    assert "`await`" in md
    assert "- Item one" in md
    assert "secret script" not in md
    assert "color: red" not in md
    assert "hidden vector" not in md
    assert "Enable JavaScript" not in md

    _, short_md, short_truncated = extract_readable_markdown(html, max_chars=25)
    assert short_truncated is True
    assert len(short_md) <= 25


# ── 2. Strict base-only weight invariant ─────────────────────────────────────


def test_base_weights_catalog_resolution_and_abliterated_blocking():
    base_ready = check_base_weights_catalog(_catalog())
    assert base_ready.available is True
    assert base_ready.model_id == "inkling-2-mini-iq4-nl"
    assert base_ready.hot_swap_required is False
    assert base_ready.weight_variant == "base"
    assert base_ready.task_class == "harness"

    # Selected is abliterated, matching base is ALSO downloaded -> allowed with hot-swap.
    both_downloaded = check_base_weights_catalog(
        _catalog(
            selected_model_id="inkling-2-mini-abliterated-iq4-nl",
            models=[
                {
                    "id": "inkling-2-mini-abliterated-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
                {
                    "id": "inkling-2-mini-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
            ],
        )
    )
    assert both_downloaded.available is True
    assert both_downloaded.model_id == "inkling-2-mini-iq4-nl"
    assert both_downloaded.hot_swap_required is True
    assert both_downloaded.only_abliterated_downloaded is False

    # Only abliterated is downloaded -> strictly blocked with plain-language reason.
    abliterated_only = check_base_weights_catalog(
        _catalog(
            selected_model_id="inkling-2-mini-abliterated-iq4-nl",
            models=[
                {
                    "id": "inkling-2-mini-abliterated-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
                {
                    "id": "inkling-2-mini-iq4-nl",
                    "kind": "llm",
                    "status": "not_downloaded",
                    "inference_available": False,
                },
            ],
        )
    )
    assert abliterated_only.available is False
    assert abliterated_only.only_abliterated_downloaded is True
    assert "Standard model isn't downloaded yet" in (abliterated_only.reason or "")

    # Q8 abliterated selected with only IQ4 base downloaded -> blocked because
    # Hikari resolves weight_variant="base" within the selected precision family.
    precision_mismatch = check_base_weights_catalog(
        _catalog(
            selected_model_id="inkling-2-mini-abliterated-q8-0",
            models=[
                {
                    "id": "inkling-2-mini-abliterated-q8-0",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
                {
                    "id": "inkling-2-mini-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
            ],
        )
    )
    assert precision_mismatch.available is False
    assert precision_mismatch.model_id == "inkling-2-mini-q8-0"


def test_web_search_blocks_when_only_abliterated_is_downloaded():
    async def scenario():
        recorded: list[dict[str, Any]] = []
        web_calls: list[str] = []
        only_abliterated = _catalog(
            selected_model_id="inkling-2-mini-abliterated-iq4-nl",
            models=[
                {
                    "id": "inkling-2-mini-abliterated-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                }
            ],
        )
        inference, hikari_client = _make_hikari_inference(
            catalog=only_abliterated, recorded_requests=recorded
        )
        web_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: (web_calls.append(str(req.url)), httpx.Response(200))[1]
            )
        )
        try:
            with pytest.raises(WebAccessBlockedError) as exc_info:
                await web_search(
                    "python asyncio documentation",
                    inference=inference,
                    http_client=web_client,
                )
            assert exc_info.value.code == "base_weights_unavailable"
            assert "Standard model isn't downloaded yet" in str(exc_info.value)
            # Never called /v1/decisions and never touched DuckDuckGo.
            assert [r["path"] for r in recorded] == ["/v1/models"]
            assert web_calls == []
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


def test_ensure_base_weights_rejects_explicit_abliterated_or_persona_chat():
    async def scenario():
        with pytest.raises(WebAccessBlockedError) as err1:
            await ensure_base_weights_for_web(
                catalog=_catalog(), weight_variant="abliterated"
            )
        assert err1.value.code == "base_weights_required"

        with pytest.raises(WebAccessBlockedError) as err2:
            await ensure_base_weights_for_web(
                catalog=_catalog(), task_class="persona_chat"
            )
        assert err2.value.code == "base_weights_required"

    asyncio.run(scenario())


def test_web_search_hot_swaps_to_base_when_abliterated_is_active():
    async def scenario():
        recorded: list[dict[str, Any]] = []
        both_catalog = _catalog(
            selected_model_id="inkling-2-mini-abliterated-iq4-nl",
            models=[
                {
                    "id": "inkling-2-mini-abliterated-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
                {
                    "id": "inkling-2-mini-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                },
            ],
        )
        inference, hikari_client = _make_hikari_inference(
            catalog=both_catalog, recorded_requests=recorded
        )
        ddg_html = """
        <div class="result web-result">
          <a class="result__a" href="/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2F">Python Docs</a>
          <a class="result__snippet">Official Python documentation.</a>
        </div>
        """

        def ddg_handler(request: httpx.Request) -> httpx.Response:
            assert str(request.url) == DUCKDUCKGO_HTML_URL
            return httpx.Response(200, text=ddg_html)

        web_client = httpx.AsyncClient(transport=httpx.MockTransport(ddg_handler))
        try:
            output = await web_search(
                "python 3.12 documentation",
                inference=inference,
                http_client=web_client,
            )
            assert output.weight_variant == "base"
            assert output.model_id == "inkling-2-mini-iq4-nl"
            assert output.hot_swap_used is True
            assert len(output.results) == 1
            assert output.results[0].url == "https://docs.python.org/3/"
            decision_reqs = [r for r in recorded if r["path"] == "/v1/decisions"]
            assert len(decision_reqs) == 1
            assert decision_reqs[0]["body"]["weight_variant"] == "base"
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


# ── 3. SSRF protection & bounded fetch ───────────────────────────────────────


@pytest.mark.parametrize(
    "blocked_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/archive.tar.gz",
        "gopher://127.0.0.1:6379/_INFO",
        "javascript:alert(1)",
        "data:text/html,<h1>hi</h1>",
        "https://user:pass@example.com/page",
        "https://admin@example.com/page",
        "http://localhost/admin",
        "http://api.localhost:8080/health",
        "http://printer.local/status",
        "http://router.lan/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://nas.home.arpa/files",
        "http://intranet/secret",
        "http://127.0.0.1:8000/status",
        "http://10.0.0.5/internal",
        "http://172.16.4.10/dashboard",
        "http://192.168.1.1/router",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.12/tailscale-node",
        "http://0.0.0.0/",
        "http://224.0.0.1/",
        "http://255.255.255.255/",
        "http://[::1]:8000/",
        "http://[fc00::1]/",
        "http://[fd12:3456::1]/",
        "http://[fe80::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/",
        "http://[::ffff:10.0.0.1]/",
        "http://[2002:7f00:0001::1]/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "http://127.1/",
    ],
)
def test_validate_public_url_blocks_ssrf_targets(blocked_url: str):
    async def scenario():
        with pytest.raises(WebAccessBlockedError) as exc_info:
            await validate_public_url(blocked_url, resolve_host=_public_dns)
        assert exc_info.value.code == "ssrf_blocked"

    asyncio.run(scenario())


def test_validate_public_url_blocks_private_or_mixed_dns_records():
    async def mixed_dns(host: str, port: int) -> list[str]:
        del host, port
        return ["93.184.216.34", "10.0.0.2"]

    async def ipv6_loopback_dns(host: str, port: int) -> list[str]:
        del host, port
        return ["::1"]

    async def failing_dns(host: str, port: int) -> list[str]:
        del host, port
        raise OSError("DNS lookup failed")

    async def scenario():
        with pytest.raises(WebAccessBlockedError):
            await validate_public_url(
                "https://mixed.example.com/", resolve_host=mixed_dns
            )
        with pytest.raises(WebAccessBlockedError):
            await validate_public_url(
                "https://loop.example.com/", resolve_host=ipv6_loopback_dns
            )
        with pytest.raises(WebAccessBlockedError) as err:
            await validate_public_url(
                "https://missing.example.com/", resolve_host=failing_dns
            )
        assert err.value.code == "dns_resolution_failed"

    asyncio.run(scenario())


def test_web_fetch_blocks_redirect_to_private_ip_or_private_dns():
    async def scenario():
        inference, hikari_client = _make_hikari_inference()
        seen_urls: list[str] = []

        async def resolver(host: str, port: int) -> list[str]:
            del port
            if host == "public.example.com":
                return ["93.184.216.34"]
            if host == "rebind.example.com":
                return ["192.168.1.50"]
            return ["93.184.216.34"]

        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            seen_urls.append(url)
            if url == "https://public.example.com/to-metadata":
                return httpx.Response(
                    302,
                    headers={"Location": "http://169.254.169.254/latest/meta-data/"},
                )
            if url == "https://public.example.com/to-private-dns":
                return httpx.Response(
                    302, headers={"Location": "https://rebind.example.com/admin"}
                )
            raise AssertionError(f"Should never have requested private target: {url}")

        web_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(WebAccessBlockedError) as err1:
                await web_fetch(
                    "https://public.example.com/to-metadata",
                    inference=inference,
                    http_client=web_client,
                    resolve_host=resolver,
                )
            assert err1.value.code == "ssrf_blocked"
            assert err1.value.audit_event is not None
            assert "169.254.169.254" in err1.value.audit_event.target_summary

            with pytest.raises(WebAccessBlockedError) as err2:
                await web_fetch(
                    "https://public.example.com/to-private-dns",
                    inference=inference,
                    http_client=web_client,
                    resolve_host=resolver,
                )
            assert err2.value.code == "ssrf_blocked"
            assert seen_urls == [
                "https://public.example.com/to-metadata",
                "https://public.example.com/to-private-dns",
            ]
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


def test_web_fetch_follows_safe_public_redirect_and_bounds_size():
    async def scenario():
        inference, hikari_client = _make_hikari_inference()

        def handler(request: httpx.Request) -> httpx.Response:
            if str(request.url) == "https://example.com/start":
                return httpx.Response(
                    301, headers={"Location": "https://docs.example.org/final"}
                )
            if str(request.url) == "https://docs.example.org/final":
                body = (
                    "<html><head><title>Public Guide</title></head><body>"
                    "<h1>Guide</h1><p>" + ("word " * 400) + "</p></body></html>"
                )
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=body.encode("utf-8"),
                )
            if str(request.url) == "https://docs.example.org/binary.pdf":
                return httpx.Response(
                    200,
                    headers={"content-type": "application/pdf"},
                    content=b"%PDF-1.7 binary",
                )
            return httpx.Response(404)

        web_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            result = await web_fetch(
                "https://example.com/start",
                inference=inference,
                http_client=web_client,
                resolve_host=_public_dns,
                max_response_bytes=500,
                max_chars=250,
            )
            assert result.url == "https://example.com/start"
            assert result.final_url == "https://docs.example.org/final"
            assert result.title == "Public Guide"
            assert result.truncated is True
            assert len(result.content) <= 250
            assert result.weight_variant == "base"

            with pytest.raises(ServiceError) as err:
                await web_fetch(
                    "https://docs.example.org/binary.pdf",
                    inference=inference,
                    http_client=web_client,
                    resolve_host=_public_dns,
                )
            assert err.value.code == "unsupported_content_type"
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


# ── 4. Privacy pre-checks, Hikari Decision gate, sanitize/retry & audit ──────


@pytest.mark.parametrize(
    ("kind", "text", "expected_rule"),
    [
        ("query", "contact alice.smith@example.com for details", "email"),
        ("query", "read /home/alice/private/notes.md", "local_path"),
        ("query", r"open C:\Users\Alice\Documents\taxes.xlsx", "local_path"),
        ("query", "key sk-proj-abcdefghijklmnopqrstuvwxyz1234", "secret_token"),
        ("query", "ghp_1234567890abcdefghij1234567890abcd", "secret_token"),
        ("query", "api_key=supersecretvalue999", "secret_token"),
        ("query", "my ssn is 123-45-6789", "sensitive_identifier"),
        ("url", "https://example.com/cb?api_key=mysecret12345", "secret_token"),
        ("url", "https://example.com/cb?session_id=abc123", "secret_query_param"),
        ("url", "https://example.com/user?email=bob@company.org", "email"),
    ],
)
def test_deterministic_privacy_prechecks_block_private_data(
    kind: str, text: str, expected_rule: str
):
    result = deterministic_privacy_check(text, kind=kind)  # type: ignore[arg-type]
    assert result.allowed is False
    assert result.matched_rule == expected_rule
    # Never echo the raw secret/email/path in the block reason.
    assert text not in result.reason


def test_deterministic_privacy_precheck_allows_clean_public_queries_and_urls():
    assert deterministic_privacy_check(
        "Python 3.12 asyncio taskgroup tutorial", kind="query"
    ).allowed
    assert deterministic_privacy_check(
        "https://docs.python.org/3/library/asyncio.html", kind="url"
    ).allowed
    assert deterministic_privacy_check(
        "https://example.com/home/news", kind="url"
    ).allowed

    blocked = deterministic_privacy_check(
        "notes about Project Hyperion launch",
        kind="query",
        private_terms=["Project Hyperion"],
    )
    assert blocked.allowed is False
    assert blocked.matched_rule == "private_context"
    assert "Hyperion" not in blocked.reason


def test_privacy_decision_gate_blocks_and_never_logs_raw_secrets(caplog):
    async def scenario():
        recorded: list[dict[str, Any]] = []
        web_calls: list[str] = []
        audit_events: list[WebAuditEvent] = []
        inference, hikari_client = _make_hikari_inference(
            decision_scores={
                "is_public_topic_only": 0.12,
                "contains_private_data": 0.91,
            },
            recorded_requests=recorded,
        )
        web_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: (web_calls.append(str(req.url)), httpx.Response(200))[1]
            )
        )
        service = WebResearchClient(
            inference=inference,
            http_client=web_client,
            resolve_host=_public_dns,
            rate_limiter=AsyncRateLimiter(0.0),
            audit_sink=audit_events.append,
        )
        try:
            with caplog.at_level(logging.INFO, logger="kadan.runner.tools.web"):
                # 1. Decision-rejected query
                with pytest.raises(WebAccessBlockedError) as err1:
                    await service.web_search("Jane Doe 742 Evergreen Terrace")
                assert err1.value.code == "privacy_blocked"
                assert err1.value.category == "privacy_decision"
                assert err1.value.audit_event is not None
                assert "Evergreen" not in err1.value.audit_event.model_dump_json()

                # 2. Deterministic secret-blocked query (must NOT even call /v1/decisions)
                secret_val = "sk-proj-supersecret9876543210abcdef"
                with pytest.raises(WebAccessBlockedError) as err2:
                    await service.web_search(f"debug {secret_val}")
                assert err2.value.code == "privacy_blocked"
                assert err2.value.category == "privacy_precheck"
                assert secret_val not in err2.value.audit_event.model_dump_json()

            assert "Evergreen" not in caplog.text
            assert secret_val not in caplog.text
            assert web_calls == []
            assert len(audit_events) == 2
            # Only 1 Decision call (the secret query was stopped deterministically first).
            assert len([r for r in recorded if r["path"] == "/v1/decisions"]) == 1
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


def test_privacy_decision_gate_fails_closed_on_hikari_error():
    async def scenario():
        web_calls: list[str] = []
        inference, hikari_client = _make_hikari_inference(decision_status=503)
        web_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: (web_calls.append(str(req.url)), httpx.Response(200))[1]
            )
        )
        try:
            with pytest.raises(WebAccessBlockedError) as exc_info:
                await web_search(
                    "general astronomy facts",
                    inference=inference,
                    http_client=web_client,
                )
            assert exc_info.value.code == "privacy_blocked"
            assert exc_info.value.category == "privacy_error"
            assert web_calls == []
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


def test_web_search_sanitize_and_retry_rechecks_privacy_on_base():
    async def scenario():
        recorded: list[dict[str, Any]] = []
        inference, hikari_client = _make_hikari_inference(
            decision_scores=[
                {"is_public_topic_only": 0.15, "contains_private_data": 0.88},
                {"is_public_topic_only": 0.95, "contains_private_data": 0.04},
            ],
            completion_text="python asyncio best practices",
            recorded_requests=recorded,
        )
        ddg_html = """
        <div class="result web-result">
          <a class="result__a" href="https://example.org/asyncio">Asyncio Guide</a>
          <div class="result__snippet">Best practices for Python asyncio.</div>
        </div>
        """
        web_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(200, text=ddg_html)
            )
        )
        service = WebSearchService(
            inference=inference,
            http_client=web_client,
            rate_limiter=AsyncRateLimiter(0.0),
        )
        try:
            result = await service.web_search(
                "Alice's internal project asyncio bug",
                sanitize_on_block=True,
            )
            assert result.sanitized is True
            assert result.query == "python asyncio best practices"
            assert result.audit.outcome == "sanitized_and_allowed"
            assert len(result.results) == 1
            # Both Decision checks AND the rewrite completion ran on base weights.
            decisions = [r for r in recorded if r["path"] == "/v1/decisions"]
            completions = [r for r in recorded if r["path"] == "/v1/chat/completions"]
            assert len(decisions) == 2
            assert all(r["body"]["weight_variant"] == "base" for r in decisions)
            assert len(completions) == 1
            assert completions[0]["body"]["weight_variant"] == "base"
            # Audit log records initial block + sanitized allow.
            assert [e.outcome for e in service.audit_log] == [
                "blocked",
                "sanitized_and_allowed",
            ]
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


def test_web_search_falls_back_to_duckduckgo_lite_and_respects_rate_limiter():
    async def scenario():
        inference, hikari_client = _make_hikari_inference()
        requested_endpoints: list[str] = []
        sleeps: list[float] = []
        now = 100.0

        def fake_clock() -> float:
            return now

        async def fake_sleep(seconds: float) -> None:
            nonlocal now
            sleeps.append(seconds)
            now += seconds

        lite_html = """
        <table>
          <tr><td><a class="result-link" href="https://example.org/lite">Lite Result</a></td></tr>
          <tr><td class="result-snippet">Served by DuckDuckGo Lite.</td></tr>
        </table>
        """

        def handler(request: httpx.Request) -> httpx.Response:
            requested_endpoints.append(str(request.url))
            if str(request.url) == DUCKDUCKGO_HTML_URL:
                return httpx.Response(202, text="Please wait")
            if str(request.url) == DUCKDUCKGO_LITE_URL:
                return httpx.Response(200, text=lite_html)
            return httpx.Response(404)

        web_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        limiter = AsyncRateLimiter(1.5, clock=fake_clock, sleep=fake_sleep)
        service = WebSearchService(
            inference=inference,
            http_client=web_client,
            rate_limiter=limiter,
        )
        try:
            first = await service.web_search("first public query")
            second = await service.web_search("second public query")
            assert len(first.results) == 1
            assert first.results[0].url == "https://example.org/lite"
            assert len(second.results) == 1
            assert requested_endpoints == [
                DUCKDUCKGO_HTML_URL,
                DUCKDUCKGO_LITE_URL,
                DUCKDUCKGO_HTML_URL,
                DUCKDUCKGO_LITE_URL,
            ]
            assert sleeps == [1.5]
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())


# ── 5. Tool registry isolation & argument schema validation ──────────────────


def test_web_tools_are_exported_cleanly_without_exposing_to_daytime_chat_yet():
    assert set(WEB_TOOLS_BY_NAME) == {"web_search", "web_fetch"}
    assert len(WEB_TOOLS) == 2
    # Daytime chat exposure belongs to #591, not #586.
    assert "web_search" not in {t.name for t in CONVERSATION_TOOLS}
    assert "web_fetch" not in {t.name for t in CONVERSATION_TOOLS}
    assert "web_search" not in {t.name for t in ALL_TOOLS}
    assert "web_fetch" not in {t.name for t in ALL_TOOLS}

    valid_search = WebSearchArguments.model_validate(
        {"query": "  python   asyncio  ", "max_results": 3}
    )
    assert valid_search.query == "python asyncio"
    assert valid_search.max_results == 3

    valid_fetch = WebFetchArguments.model_validate(
        {"url": "  https://example.org/docs  ", "max_chars": 4000}
    )
    assert valid_fetch.url == "https://example.org/docs"

    for bad_search in (
        {"query": "   "},
        {"query": "ok", "max_results": True},
        {"query": "ok", "max_results": 0},
        {"query": "ok", "max_results": 11},
        {"query": "ok", "extra_field": 1},
    ):
        with pytest.raises(ValidationError):
            WebSearchArguments.model_validate(bad_search)

    for bad_fetch in (
        {"url": "   "},
        {"url": "https://example.org", "max_chars": False},
        {"url": "https://example.org", "max_chars": 100},
        {"url": "https://example.org", "unknown": True},
    ):
        with pytest.raises(ValidationError):
            WebFetchArguments.model_validate(bad_fetch)


def test_web_fetch_blocks_abliterated_only_and_redirect_loops_and_privacy_rejection():
    async def scenario():
        only_abliterated = _catalog(
            selected_model_id="inkling-2-mini-abliterated-iq4-nl",
            models=[
                {
                    "id": "inkling-2-mini-abliterated-iq4-nl",
                    "kind": "llm",
                    "status": "complete",
                    "inference_available": True,
                }
            ],
        )
        ab_inf, ab_client = _make_hikari_inference(catalog=only_abliterated)
        ok_inf, ok_client = _make_hikari_inference()
        deny_inf, deny_client = _make_hikari_inference(
            decision_scores={
                "is_public_topic_only": 0.10,
                "contains_private_data": 0.90,
            }
        )
        loop_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    302, headers={"Location": "https://example.org/loop"}
                )
            )
        )
        try:
            with pytest.raises(WebAccessBlockedError) as err1:
                await web_fetch(
                    "https://example.org/doc",
                    inference=ab_inf,
                    http_client=loop_client,
                    resolve_host=_public_dns,
                )
            assert err1.value.code == "base_weights_unavailable"

            with pytest.raises(WebAccessBlockedError) as err2:
                await web_fetch(
                    "https://example.org/private-profile",
                    inference=deny_inf,
                    http_client=loop_client,
                    resolve_host=_public_dns,
                )
            assert err2.value.code == "privacy_blocked"

            with pytest.raises(WebAccessBlockedError) as err3:
                await web_fetch(
                    "https://example.org/loop",
                    inference=ok_inf,
                    http_client=loop_client,
                    resolve_host=_public_dns,
                    max_redirects=2,
                )
            assert err3.value.code == "ssrf_blocked"
        finally:
            await ab_client.aclose()
            await ok_client.aclose()
            await deny_client.aclose()
            await loop_client.aclose()

    asyncio.run(scenario())


def test_structured_web_tools_dispatch_through_conversation_contract():
    async def scenario():
        inference, hikari_client = _make_hikari_inference()
        ddg_html = """
        <div class="result web-result">
          <a class="result__a" href="https://example.org/page">Example Page</a>
          <a class="result__snippet">Public snippet.</a>
        </div>
        """
        page_html = "<html><head><title>Example</title></head><body><p>Hello world.</p></body></html>"

        def handler(request: httpx.Request) -> httpx.Response:
            if str(request.url) == DUCKDUCKGO_HTML_URL:
                return httpx.Response(200, text=ddg_html)
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=page_html,
            )

        web_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        service = WebSearchService(
            inference=inference,
            http_client=web_client,
            resolve_host=_public_dns,
            rate_limiter=AsyncRateLimiter(0.0),
        )

        class FakeConversation:
            async def web_search(self, args: WebSearchArguments) -> dict[str, Any]:
                return await service.search_as_tool_result(args)

            async def web_fetch(self, args: WebFetchArguments) -> dict[str, Any]:
                return await service.fetch_as_tool_result(args)

        config = {"configurable": {"conversation": FakeConversation()}}
        try:
            search_res = await WEB_TOOLS_BY_NAME["web_search"].ainvoke(
                {"query": "example topic", "max_results": 2}, config=config
            )
            assert search_res["weight_variant"] == "base"
            assert search_res["results"][0]["url"] == "https://example.org/page"

            fetch_res = await WEB_TOOLS_BY_NAME["web_fetch"].ainvoke(
                {"url": "https://example.org/page", "max_chars": 1000}, config=config
            )
            assert fetch_res["weight_variant"] == "base"
            assert fetch_res["title"] == "Example"
            assert "Hello world." in fetch_res["content"]
        finally:
            await hikari_client.aclose()
            await web_client.aclose()

    asyncio.run(scenario())
