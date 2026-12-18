import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import settings
from app.engine.nodes.base import NodeResult, register_node_handler
from app.engine.template import resolve_template
from app.schemas.graph import GraphNode, WebhookNode


class SSRFBlockedError(Exception):
    """Raised when a webhook URL resolves to a disallowed private/local address."""


def _is_disallowed_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_webhook_url(url: str, allow_private: bool) -> None:
    """Validate URL scheme and block localhost/private/link-local IPs unless allowed."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SSRFBlockedError(f"Invalid webhook URL: {url}")

    if allow_private:
        return

    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise SSRFBlockedError(f"Blocked webhook host: {host}")

    try:
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            raise SSRFBlockedError(f"Blocked private/loopback IP: {host}")
        return
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise SSRFBlockedError(f"Could not resolve webhook host: {host}") from exc

    for info in infos:
        ip_str = info[4][0]
        if _is_disallowed_ip(ip_str):
            raise SSRFBlockedError(f"Blocked resolved IP {ip_str} for host {host}")


def _parse_response_body(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception:
        return resp.text


async def handle_webhook(
    node: GraphNode,
    context: dict[str, Any],
    runtime_opts: dict[str, Any],
) -> NodeResult:
    assert isinstance(node, WebhookNode)
    url = str(resolve_template(node.config.url, context))
    headers = resolve_template(node.config.headers, context)
    body = resolve_template(node.config.body, context) if node.config.body is not None else None
    method = node.config.method

    transport: httpx.AsyncBaseTransport | None = runtime_opts.get("transport")
    allow_private = bool(
        runtime_opts.get("allow_private_webhooks", settings.allow_private_webhooks)
    )
    # Only skip SSRF check when explicitly allowed or using an in-memory MockTransport in tests
    if transport is None:
        validate_webhook_url(url, allow_private)
    else:
        # Still enforce SSRF check if caller didn't opt out (so SSRF tests can verify blocking!)
        if not runtime_opts.get("skip_ssrf_for_mock", False):
            validate_webhook_url(url, allow_private)

    attempts = max(1, node.config.retry.attempts)
    backoff = node.config.retry.backoff_sec
    last_error: str | None = None
    last_output: dict[str, Any] | None = None

    async with httpx.AsyncClient(
        timeout=node.config.timeout_sec,
        transport=transport,
    ) as client:
        for attempt in range(1, attempts + 1):
            try:
                kwargs: dict[str, Any] = {"headers": headers}
                if body is not None and method in ("POST", "PUT", "PATCH"):
                    if isinstance(body, (dict, list)):
                        kwargs["json"] = body
                    else:
                        kwargs["content"] = str(body)

                resp = await client.request(method, url, **kwargs)
                last_output = {
                    "status_code": resp.status_code,
                    "body": _parse_response_body(resp),
                    "headers": dict(resp.headers),
                }
                if resp.status_code < 400:
                    return NodeResult(
                        output=last_output,
                        handle="default",
                        status="success",
                        attempt=attempt,
                        node_input={"method": method, "url": url, "headers": headers, "body": body},
                    )
                last_error = f"HTTP {resp.status_code}"
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"

            if attempt < attempts and backoff > 0:
                await asyncio.sleep(backoff)

    failure_handle = "failure" if node.config.on_failure == "branch" else "halt"
    return NodeResult(
        output=last_output,
        handle=failure_handle,
        status="failed",
        error=last_error or "Webhook request failed",
        attempt=attempts,
        node_input={"method": method, "url": url, "headers": headers, "body": body},
    )


register_node_handler("webhook", handle_webhook)
