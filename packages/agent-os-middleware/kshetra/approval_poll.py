"""wait_for_approval() — poll the Kshetra backend until a human approves or denies.

Usage::

    from kshetra import middleware, ApprovalRequiredError, wait_for_approval
    from langchain.agents import create_agent

    agent = create_agent(model=llm, tools=[...], middleware=[
        middleware(runtime="langchain", policy=str(POLICY_PATH), gate_approvals=True),
    ])

    try:
        result = agent.invoke({"messages": [{"role": "user", "content": user_input}]})
    except ApprovalRequiredError as e:
        print(f"⏳ Waiting for human review… (ref: {e.event_id})")
        decision = await wait_for_approval(e.event_id, timeout=120)
        if decision == "approved":
            ...  # re-run without the gating middleware
        else:
            print("❌ Request was denied.")

Non-dashboard users: set KSHETRA_APPROVAL_WEBHOOK_URL so the backend fires a
notification to your Slack/Teams/email endpoint. A reviewer calls
POST /api/v1/approvals/{id}/approve (or /deny) from their own tool, and
wait_for_approval() resolves automatically.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)

_DEFAULT_POLL_INTERVAL = 5.0   # seconds between polls
_DEFAULT_TIMEOUT = 300.0       # seconds before TimeoutError


def _build_base_url(dsn: str | None) -> tuple[str, str]:
    """Return (base_url, api_key) from a DSN like http://key@host/path."""
    raw = dsn or os.getenv("KSHETRA_DSN", "")
    if not raw:
        raise ValueError(
            "No DSN provided. Pass dsn= or set KSHETRA_DSN to the ingest endpoint "
            "(e.g. http://dev@localhost:8000/api/v1/ingest)."
        )
    parsed = urlparse(raw)
    api_key = parsed.username or ""
    host = parsed.hostname or ""
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    # Strip the /api/v1/ingest path suffix — we want the base URL only
    scheme = parsed.scheme or "http"
    base = f"{scheme}://{netloc}"
    return base, api_key


async def wait_for_approval(
    event_id: str,
    *,
    dsn: str | None = None,
    api_key: str | None = None,
    poll_interval: float = _DEFAULT_POLL_INTERVAL,
    timeout: float = _DEFAULT_TIMEOUT,
) -> str:
    """Poll GET /api/v1/approvals/by-event/{event_id} until resolved.

    Args:
        event_id:      The event_id from ApprovalRequiredError.event_id.
        dsn:           Kshetra DSN (e.g. ``http://key@localhost:8000/api/v1/ingest``).
                       Defaults to the KSHETRA_DSN env var.
        api_key:       API key override. If omitted, extracted from the DSN username.
        poll_interval: Seconds between polls (default 5).
        timeout:       Total seconds to wait before raising TimeoutError (default 300).

    Returns:
        ``"approved"`` or ``"denied"``

    Raises:
        TimeoutError:  Approval not received within *timeout* seconds.
        ValueError:    No DSN configured.
    """
    base_url, dsn_key = _build_base_url(dsn)
    key = api_key or dsn_key
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    url = f"{base_url}/api/v1/approvals/by-event/{event_id}"

    deadline = time.monotonic() + timeout
    attempt = 0

    async with httpx.AsyncClient(timeout=10.0) as client:
        while True:
            attempt += 1
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Approval for event {event_id} not received within {timeout}s. "
                    "Check the Approvals inbox in the Kshetra dashboard."
                )

            try:
                resp = await client.get(url, headers=headers)
            except Exception as exc:
                log.debug("Poll attempt %d failed (%s) — retrying", attempt, exc)
                await asyncio.sleep(min(poll_interval, remaining))
                continue

            if resp.status_code == 404:
                # WAL hasn't flushed yet or event_id not found — treat as pending
                log.debug("Poll attempt %d: approval record not yet created — waiting", attempt)
                await asyncio.sleep(min(poll_interval, remaining))
                continue

            if resp.status_code == 401:
                raise PermissionError(
                    "Approval poll rejected with 401 — check your API key. "
                    f"DSN: {base_url}"
                )

            if not resp.is_success:
                log.debug("Poll attempt %d: HTTP %d — retrying", attempt, resp.status_code)
                await asyncio.sleep(min(poll_interval, remaining))
                continue

            data = resp.json()
            status: str = data.get("status", "pending")

            if status == "pending":
                log.debug("Poll attempt %d: still pending", attempt)
                await asyncio.sleep(min(poll_interval, remaining))
                continue

            if status == "approved":
                log.info("Approval received for event %s (attempt %d)", event_id, attempt)
                return "approved"

            if status in ("denied", "timed_out"):
                log.info("Approval %s for event %s (attempt %d)", status, event_id, attempt)
                return "denied"

            # Unknown status — keep polling
            log.debug("Poll attempt %d: unknown status %r — retrying", attempt, status)
            await asyncio.sleep(min(poll_interval, remaining))
